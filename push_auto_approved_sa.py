import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from google.oauth2 import service_account
from googleapiclient.discovery import build

SHEETS_SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def get_sheets_service(sa_file: str | None = None) -> Any:
    key_path = Path(
        sa_file or os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE") or ".secrets/sheets-service-account.json"
    ).expanduser().resolve()

    if not key_path.exists():
        raise FileNotFoundError(
            f"Service account key not found at '{key_path}'. "
            "Set $env:GOOGLE_SERVICE_ACCOUNT_FILE or place the key file at that path."
        )

    creds = service_account.Credentials.from_service_account_file(
        str(key_path), scopes=SHEETS_SCOPES
    )
    return build("sheets", "v4", credentials=creds).spreadsheets()


def load_packets_by_id(data_dir: Path) -> dict[str, dict[str, Any]]:
    packets_file = data_dir / "approved_packets.json"
    if not packets_file.exists():
        return {}
    raw = json.loads(packets_file.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        return {str(k).strip(): v for k, v in raw.items() if isinstance(v, dict)}
    if isinstance(raw, list):
        return {
            str(item.get("casefile_id", "")).strip(): item
            for item in raw
            if isinstance(item, dict) and item.get("casefile_id")
        }
    return {}


def load_cover_letter(data_dir: Path, casefile_id: str, packet: dict[str, Any]) -> str:
    apps_dir = data_dir / "applications"
    if apps_dir.exists():
        for candidate in (
            apps_dir / casefile_id / "cover_letter.txt",
            apps_dir / casefile_id / "cover_letter.md",
            apps_dir / f"{casefile_id}_cover_letter.txt",
            apps_dir / f"{casefile_id}_cover_letter.md",
        ):
            if candidate.exists():
                text = candidate.read_text(encoding="utf-8").strip()
                if text:
                    return text
        for p in apps_dir.rglob("*cover*"):
            if casefile_id in str(p) and p.is_file():
                text = p.read_text(encoding="utf-8").strip()
                if text:
                    return text

    company = str(packet.get("company", "")).strip()
    title = str(packet.get("title", "")).strip()
    location = str(packet.get("location", "")).strip()
    url = str(packet.get("canonical_url", "")).strip()
    loc_phrase = f" in {location}" if location else ""
    ref_line = f"\n\nPosting Reference: {url}" if url else ""
    return (
        f"Dear Hiring Team at {company},\n\n"
        f"I am writing to express my strong interest in the {title} role{loc_phrase}. "
        "I build AI-assisted workflow systems, deterministic guardrails, and structured evaluation harnesses "
        "in Python with Google Workspace integrations, focusing on turning reliable agent capabilities into "
        "measurable operational workflows with clear human-in-the-loop boundaries and governance.\n\n"
        "Combining hands-on AI systems engineering with GRC and IT auditing principles allows me to translate "
        "user and go-to-market needs into safe, high-trust workflows, and I would love to discuss how I can "
        f"support {company}'s product goals.\n\n"
        f"Sincerely,\nGetamesay Assefa Zegeye{ref_line}"
    )


def fetch_applied_ids(db_path: Path) -> set[str]:
    if not db_path.exists():
        return set()
    conn = sqlite3.connect(str(db_path))
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "application_attempts" not in tables:
            return set()
        cols = [r[1] for r in conn.execute("PRAGMA table_info(application_attempts)").fetchall()]
        if "casefile_id" not in cols:
            return set()
        status_col = next((c for c in ("status", "state", "outcome") if c in cols), None)
        if status_col:
            rows = conn.execute(
                f"SELECT DISTINCT casefile_id FROM application_attempts WHERE UPPER({status_col}) IN ('SUBMITTED', 'APPLIED', 'SUCCESS', 'COMPLETED')"
            ).fetchall()
        else:
            rows = conn.execute("SELECT DISTINCT casefile_id FROM application_attempts").fetchall()
        return {str(r[0]).strip() for r in rows if r and r[0]}
    finally:
        conn.close()


def fetch_approved_rows(data_dir: Path) -> list[dict[str, Any]]:
    db_path = data_dir / "state.db"
    packets = load_packets_by_id(data_dir)
    applied_ids = fetch_applied_ids(db_path)

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT casefile_id, company, title, canonical_url, state, updated_at
            FROM casefiles
            WHERE state = 'APPROVED'
            ORDER BY updated_at ASC, company ASC, title ASC
            """
        ).fetchall()
    finally:
        conn.close()

    enriched: list[dict[str, Any]] = []
    fallback_ts = datetime.now(timezone.utc).isoformat()
    for r in rows:
        db_row = dict(r)
        cid = str(db_row.get("casefile_id", "")).strip()
        pkt = packets.get(cid, {})

        score = pkt.get("overall_score")
        rec = pkt.get("recommendation")
        if score is not None and str(score).strip() != "":
            fit_score = f"{score} ({rec})" if rec else str(score)
        else:
            fit_score = f"None ({rec or 'N/A'})"

        bullets_raw = pkt.get("resume_bullets", "")
        if isinstance(bullets_raw, list):
            bullets = "; ".join(str(b).strip() for b in bullets_raw if str(b).strip())
        else:
            bullets = str(bullets_raw or "").strip()

        merged = {
            "company": str(pkt.get("company") or db_row.get("company") or "").strip(),
            "title": str(pkt.get("title") or db_row.get("title") or "").strip(),
            "casefile_id": cid,
            "location": str(pkt.get("location") or "").strip(),
            "fit_score": fit_score,
            "canonical_url": str(pkt.get("canonical_url") or db_row.get("canonical_url") or "").strip(),
            "approved_at": str(pkt.get("approved_at") or db_row.get("updated_at") or fallback_ts).strip(),
            "tailored_summary": str(pkt.get("tailored_summary") or "").strip(),
            "resume_bullets": bullets,
            "outreach_draft": str(pkt.get("outreach_draft") or "").strip(),
            "status": "Approved - Ready to Submit",
            "cover_letter": load_cover_letter(data_dir, cid, {**db_row, **pkt}),
            "application_status": "APPLIED ON YOUR BEHALF" if cid in applied_ids else "NOT APPLIED ON YOUR BEHALF",
        }
        enriched.append(merged)
    return enriched


def build_sheet_row(job: dict[str, Any]) -> list[str]:
    return [
        job["company"],
        job["title"],
        job["casefile_id"],
        job["location"],
        job["fit_score"],
        job["canonical_url"],
        job["approved_at"],
        job["tailored_summary"],
        job["resume_bullets"],
        job["outreach_draft"],
        job["status"],
        job["cover_letter"],
        job["application_status"],
    ]


def get_sheet_rows(sheets_service: Any, spreadsheet_id: str, sheet_tab: str = "Sheet1") -> list[list[str]]:
    resp = (
        sheets_service.values()
        .get(spreadsheetId=spreadsheet_id, range=f"{sheet_tab}!A:M")
        .execute()
    )
    return resp.get("values", [])


def backfill_incomplete_rows(
    sheets_service: Any,
    spreadsheet_id: str,
    sheet_tab: str,
    sheet_rows: list[list[str]],
    jobs_by_id: dict[str, dict[str, Any]],
) -> int:
    updates: list[dict[str, Any]] = []
    for row_idx, row in enumerate(sheet_rows, start=1):
        if row_idx == 1 or len(row) < 3:
            continue
        cid = str(row[2]).strip()
        if not cid or cid not in jobs_by_id:
            continue

        padded = list(row) + [""] * max(0, 13 - len(row))
        target = build_sheet_row(jobs_by_id[cid])
        changed = False
        for col_idx in range(13):
            current_val = str(padded[col_idx]).strip()
            # Backfill blank cells, or normalize legacy bare "APPROVED" status to "Approved - Ready to Submit"
            if (not current_val and target[col_idx]) or (col_idx == 10 and current_val == "APPROVED"):
                padded[col_idx] = target[col_idx]
                changed = True

        if changed:
            updates.append(
                {
                    "range": f"{sheet_tab}!A{row_idx}:M{row_idx}",
                    "values": [padded[:13]],
                }
            )

    if not updates:
        return 0

    sheets_service.values().batchUpdate(
        spreadsheetId=spreadsheet_id,
        body={"valueInputOption": "USER_ENTERED", "data": updates},
    ).execute()
    return len(updates)


def append_approved_to_sheet(
    sheets_service: Any,
    spreadsheet_id: str,
    range_name: str,
    approved_jobs: list[dict[str, Any]],
) -> dict[str, Any]:
    values = [build_sheet_row(job) for job in approved_jobs]
    return (
        sheets_service.values()
        .append(
            spreadsheetId=spreadsheet_id,
            range=range_name,
            valueInputOption="USER_ENTERED",
            insertDataOption="INSERT_ROWS",
            body={"values": values},
        )
        .execute()
    )


def main() -> None:
    data_dir = Path(os.getenv("DRIVE_WORKFLOW_DIR", ".")).resolve() / "data"
    spreadsheet_id = os.getenv("GOOGLE_SHEET_ID", "1G7Q-vJQgj8U63cBEVDDipUmxTO1SRWpYV5H53ISsSf4")
    raw_range = os.getenv("GOOGLE_SHEET_RANGE", "Sheet1!A:M")
    sheet_tab = raw_range.split("!", 1)[0] if "!" in raw_range else "Sheet1"
    sheet_range = f"{sheet_tab}!A:M"

    approved_jobs = fetch_approved_rows(data_dir)
    if not approved_jobs:
        print("No approved records found in casefiles.")
        return

    jobs_by_id = {job["casefile_id"]: job for job in approved_jobs}
    sheets_service = get_sheets_service()
    sheet_rows = get_sheet_rows(sheets_service, spreadsheet_id, sheet_tab)

    existing_ids: set[str] = set()
    for row in sheet_rows[1:]:
        if len(row) >= 3 and str(row[2]).strip():
            existing_ids.add(str(row[2]).strip())

    backfilled = backfill_incomplete_rows(sheets_service, spreadsheet_id, sheet_tab, sheet_rows, jobs_by_id)
    new_jobs = [job for job in approved_jobs if job["casefile_id"] not in existing_ids]

    if not new_jobs:
        print(
            f"All {len(approved_jobs)} approved record(s) exist in {sheet_tab}!C:C; "
            f"backfilled {backfilled} incomplete row(s)."
        )
        return

    sheet_resp = append_approved_to_sheet(sheets_service, spreadsheet_id, sheet_range, new_jobs)
    print(
        f"Backfilled {backfilled} incomplete row(s); skipped {len(approved_jobs) - len(new_jobs)} existing row(s); "
        f"appended {sheet_resp.get('updates', {}).get('updatedRows', 0)} new row(s) across A:M."
    )


if __name__ == "__main__":
    main()
