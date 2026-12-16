import base64
import json
import os
import shutil
import sqlite3
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/spreadsheets",
]


def _resolve_auth_file(env_var: str, default_name: str) -> Path:
    explicit = os.getenv(env_var)
    if explicit:
        return Path(explicit).expanduser().resolve()

    candidates = [
        Path(default_name),
        Path("config") / default_name,
        Path("secrets") / default_name,
        Path("..") / default_name,
        Path(os.getenv("USERPROFILE", "~")) / ".config" / "durable_job_search" / default_name,
    ]
    for candidate in candidates:
        resolved = candidate.expanduser().resolve()
        if resolved.exists():
            return resolved
    return Path(default_name).resolve()


def get_credentials(
    credentials_path: str | None = None,
    token_path: str | None = None,
) -> Credentials:
    creds: Credentials | None = None
    cred_file = (
        Path(credentials_path).expanduser().resolve()
        if credentials_path
        else _resolve_auth_file("GOOGLE_CREDENTIALS_PATH", "credentials.json")
    )
    token_file = (
        Path(token_path).expanduser().resolve()
        if token_path
        else _resolve_auth_file("GOOGLE_TOKEN_PATH", "token.json")
    )

    if token_file.exists():
        creds = Credentials.from_authorized_user_file(str(token_file), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not cred_file.exists():
                raise FileNotFoundError(
                    f"OAuth client file not found at '{cred_file}'. "
                    "Place credentials.json in the project root or set $env:GOOGLE_CREDENTIALS_PATH."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(cred_file), SCOPES)
            creds = flow.run_local_server(port=0)

        token_file.parent.mkdir(parents=True, exist_ok=True)
        token_file.write_text(creds.to_json(), encoding="utf-8")

    return creds


def stage_db_from_drive(drive_db_path: Path, local_tmp_db: Path) -> Path:
    """Copy state.db from target folder/drive to local temp storage for safe SQLite writes."""
    local_tmp_db.parent.mkdir(parents=True, exist_ok=True)
    if drive_db_path.exists():
        shutil.copy2(drive_db_path, local_tmp_db)
    return local_tmp_db


def sync_db_to_drive(local_tmp_db: Path, drive_db_path: Path) -> None:
    """Persist updated SQLite DB back to target path if its drive/root is available."""
    if not local_tmp_db.exists():
        return

    anchor = Path(drive_db_path.anchor) if drive_db_path.anchor else None
    if anchor and not anchor.exists():
        print(f"Warning: Drive root '{anchor}' not found; skipping sync to '{drive_db_path}'.")
        print(f"Updated DB remains staged at: {local_tmp_db}")
        return

    drive_db_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(local_tmp_db, drive_db_path)


def qualifies_for_auto_approval(row: dict[str, Any]) -> bool:
    """
    Deterministic auto-approval predicate.
    Customize company/title/url rules as needed.
    """
    company = str(row.get("company") or "").strip().lower()
    title = str(row.get("title") or "").strip().lower()
    if not company or not title:
        return False
    allowed_keywords = (
        "software",
        "engineer",
        "ai",
        "data",
        "platform",
        "security",
        "governance",
        "operations",
        "strategy",
        "finance",
        "audit",
    )
    return any(k in title for k in allowed_keywords)


def auto_approve_awaiting_casefiles(
    db_path: Path,
    date_prefix: str | None = None,
    max_approvals: int = 100,
) -> list[dict[str, Any]]:
    """
    Find AWAITING_APPROVAL rows (optionally filtered by created_at YYYY-MM-DD prefix),
    transition qualifying rows to APPROVED, and log to step_ledger.
    """
    if not db_path.exists():
        return []

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    now_iso = datetime.now(timezone.utc).isoformat()
    approved_rows: list[dict[str, Any]] = []

    try:
        query = """
            SELECT casefile_id, company, title, canonical_url, state, created_at, updated_at
            FROM casefiles
            WHERE UPPER(COALESCE(state, '')) = 'AWAITING_APPROVAL'
        """
        params: list[Any] = []
        if date_prefix:
            query += " AND created_at LIKE ?"
            params.append(f"{date_prefix}%")
        query += " ORDER BY created_at ASC"

        candidates = [dict(r) for r in conn.execute(query, params).fetchall()]

        for row in candidates:
            if len(approved_rows) >= max_approvals:
                break
            if not qualifies_for_auto_approval(row):
                continue

            cf_id = row["casefile_id"]
            conn.execute(
                """
                UPDATE casefiles
                SET state = 'APPROVED', updated_at = ?
                WHERE casefile_id = ? AND UPPER(COALESCE(state, '')) = 'AWAITING_APPROVAL'
                """,
                (now_iso, cf_id),
            )

            ledger_payload = json.dumps(
                {
                    "casefile_id": cf_id,
                    "decision": "APPROVED",
                    "auto_approved": True,
                    "decided_at": now_iso,
                }
            )
            idempotency_key = f"{cf_id}:auto_decision_approved:v1"
            conn.execute(
                """
                INSERT OR IGNORE INTO step_ledger
                    (idempotency_key, casefile_id, step_name, output_json, committed_at)
                VALUES (?, ?, 'decision_approved', ?, ?)
                """,
                (idempotency_key, cf_id, ledger_payload, now_iso),
            )

            row["state"] = "APPROVED"
            row["updated_at"] = now_iso
            approved_rows.append(row)

        conn.commit()
    finally:
        conn.close()

    return approved_rows


def send_approval_email(
    gmail_service: Any,
    recipient_email: str,
    approved_jobs: list[dict[str, Any]],
) -> str:
    lines = [
        f"Auto-approved {len(approved_jobs)} awaiting job casefile(s):",
        "",
    ]
    for idx, job in enumerate(approved_jobs, start=1):
        lines.append(
            f"{idx}. {job.get('company')} — {job.get('title')} "
            f"| ID: {job.get('casefile_id')} "
            f"| URL: {job.get('canonical_url')}"
        )

    msg = EmailMessage()
    msg["To"] = recipient_email
    msg["Subject"] = f"Auto-Approved Job Casefiles ({len(approved_jobs)} new)"
    msg.set_content("\n".join(lines))

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
    sent = gmail_service.users().messages().send(userId="me", body={"raw": raw}).execute()
    return sent.get("id", "")


def append_approved_to_sheet(
    sheets_service: Any,
    spreadsheet_id: str,
    range_name: str,
    approved_jobs: list[dict[str, Any]],
) -> dict[str, Any]:
    approved_at = datetime.now(timezone.utc).isoformat()
    values = [
        [
            str(job.get("company", "")),
            str(job.get("title", "")),
            str(job.get("casefile_id", "")),
            "",  # Location
            "",  # Fit Score
            str(job.get("canonical_url", "")),
            approved_at,
            "",  # Tailored Summary
            "",  # Resume Bullets
            "",  # Outreach Draft
            "APPROVED",
            "",  # Cover Letter
            "AUTO_APPROVED",
        ]
        for job in approved_jobs
    ]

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
    drive_dir = Path(os.getenv("DRIVE_WORKFLOW_DIR", "."))
    drive_db = drive_dir / "data" / "state.db"
    local_db = Path(
        os.getenv("LOCAL_TMP_DB", os.path.join(os.getenv("TEMP", "."), "durable_job_search", "state.db"))
    )

    date_prefix = os.getenv("TARGET_DATE_PREFIX") or None
    recipient_email = os.getenv("NOTIFY_EMAIL", "getgad.uss@gmail.com")
    spreadsheet_id = os.getenv("GOOGLE_SHEET_ID", "1G7Q-vJQgj8U63cBEVDDipUmxTO1SRWpYV5H53ISsSf4")
    sheet_range = os.getenv("GOOGLE_SHEET_RANGE", "Sheet1!A:M")

    stage_db_from_drive(drive_db, local_db)
    approved_jobs = auto_approve_awaiting_casefiles(
        db_path=local_db,
        date_prefix=date_prefix,
    )
    sync_db_to_drive(local_db, drive_db)

    if not approved_jobs:
        print("No qualifying AWAITING_APPROVAL casefiles found to auto-approve.")
        return

    creds = get_credentials()
    gmail_service = build("gmail", "v1", credentials=creds)
    sheets_service = build("sheets", "v4", credentials=creds).spreadsheets()

    msg_id = send_approval_email(gmail_service, recipient_email, approved_jobs)
    sheet_resp = append_approved_to_sheet(sheets_service, spreadsheet_id, sheet_range, approved_jobs)

    print(f"Auto-approved {len(approved_jobs)} casefile(s).")
    print(f"Sent email notification (id: {msg_id}).")
    print(f"Updated sheet rows: {sheet_resp.get('updates', {}).get('updatedRows', 0)}.")


if __name__ == "__main__":
    main()
