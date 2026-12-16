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


def fetch_auto_approved_rows(db_path: Path) -> list[dict[str, Any]]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT c.casefile_id, c.company, c.title, c.canonical_url, c.state, c.updated_at, l.committed_at
            FROM casefiles c
            JOIN step_ledger l ON c.casefile_id = l.casefile_id
            WHERE l.idempotency_key LIKE '%:auto_decision_approved:v1'
            ORDER BY l.committed_at ASC, c.company ASC, c.title ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_existing_casefile_ids(sheets_service: Any, spreadsheet_id: str, sheet_tab: str = "Sheet1") -> set[str]:
    resp = (
        sheets_service.values()
        .get(spreadsheetId=spreadsheet_id, range=f"{sheet_tab}!C:C")
        .execute()
    )
    existing: set[str] = set()
    for row in resp.get("values", []):
        if row:
            val = str(row[0]).strip()
            if val and val.lower() != "casefile id":
                existing.add(val)
    return existing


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
            "",
            "",
            str(job.get("canonical_url", "")),
            approved_at,
            "",
            "",
            "",
            "APPROVED",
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
    db_path = Path(os.getenv("DRIVE_WORKFLOW_DIR", ".")).resolve() / "data" / "state.db"
    spreadsheet_id = os.getenv("GOOGLE_SHEET_ID", "1G7Q-vJQgj8U63cBEVDDipUmxTO1SRWpYV5H53ISsSf4")
    sheet_range = os.getenv("GOOGLE_SHEET_RANGE", "Sheet1!A:K")
    sheet_tab = sheet_range.split("!", 1)[0] if "!" in sheet_range else "Sheet1"

    approved_jobs = fetch_auto_approved_rows(db_path)
    if not approved_jobs:
        print("No auto-approved records found in step_ledger.")
        return

    sheets_service = get_sheets_service()
    existing_ids = get_existing_casefile_ids(sheets_service, spreadsheet_id, sheet_tab)
    new_jobs = [
        job for job in approved_jobs
        if str(job.get("casefile_id", "")).strip() not in existing_ids
    ]

    if not new_jobs:
        print(f"All {len(approved_jobs)} auto-approved record(s) already exist in {sheet_tab}!C:C. Nothing appended.")
        return

    sheet_resp = append_approved_to_sheet(sheets_service, spreadsheet_id, sheet_range, new_jobs)
    print(
        f"Skipped {len(approved_jobs) - len(new_jobs)} existing row(s); "
        f"appended {sheet_resp.get('updates', {}).get('updatedRows', 0)} new row(s)."
    )


if __name__ == "__main__":
    main()
