from __future__ import annotations

from pathlib import Path
from typing import Any
from job_workflow.cover_letter import generate_tailored_cover_letter


def _read_existing_custom_columns(sheet: Any) -> dict[str, dict[str, str]]:
    """Snapshot Cover Letter (Col L) and Application Status (Col M) keyed by Casefile ID (Col C)."""
    values = sheet.get_all_values()
    if not values or len(values) < 2:
        return {}

    header = [str(cell).strip() for cell in values[0]]
    casefile_idx = header.index("Casefile ID") if "Casefile ID" in header else 2
    cover_idx = header.index("Cover Letter") if "Cover Letter" in header else 11
    status_idx = header.index("Application Status") if "Application Status" in header else 12

    preserved: dict[str, dict[str, str]] = {}
    for row in values[1:]:
        if len(row) <= casefile_idx:
            continue
        casefile_id = str(row[casefile_idx]).strip()
        if not casefile_id:
            continue
        cover_letter = str(row[cover_idx]).strip() if len(row) > cover_idx else ""
        app_status = str(row[status_idx]).strip() if len(row) > status_idx else ""
        preserved[casefile_id] = {
            "cover_letter": cover_letter,
            "application_status": app_status,
        }
    return preserved


def _load_local_cover_letter(casefile_id: str, data_dir: Path = Path("data")) -> str:
    letter_path = data_dir / "applications" / casefile_id / "cover_letter.txt"
    if letter_path.is_file():
        return letter_path.read_text(encoding="utf-8").strip()
    return ""


def sync_approved_rows_to_sheet(
    credentials_path: str,
    spreadsheet_id: str,
    worksheet_name: str,
    rows: list[list[Any]],
) -> None:
    try:
        import gspread
        from gspread.utils import ValueInputOption
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "gspread is required for sync-sheets. Install it with: pip install gspread"
        ) from exc

    client = gspread.service_account(filename=credentials_path)
    sheet = client.open_by_key(spreadsheet_id).worksheet(worksheet_name)

    preserved = _read_existing_custom_columns(sheet)

    headers = [
        "Company",
        "Role",
        "Casefile ID",
        "Location",
        "Fit Score",
        "URL",
        "Approved At",
        "Tailored Summary",
        "Resume Bullets",
        "Outreach Draft",
        "Status",
        "Cover Letter",
        "Application Status",
    ]

    merged_rows: list[list[Any]] = []
    for raw_row in rows:
        base = list(raw_row[:11])
        while len(base) < 11:
            base.append("")

        casefile_id = str(base[2]).strip()
        prior = preserved.get(casefile_id, {})

        incoming_letter = str(raw_row[11]).strip() if len(raw_row) > 11 and raw_row[11] else ""
        local_letter = _load_local_cover_letter(casefile_id) if casefile_id else ""
        existing_letter = prior.get("cover_letter", "")
        cover_letter = incoming_letter or local_letter or existing_letter
        if not cover_letter:
            cover_letter = generate_tailored_cover_letter(
                {
                    "company": base[0],
                    "title": base[1],
                    "casefile_id": casefile_id,
                    "location": base[3],
                    "tailored_summary": base[7],
                    "resume_bullets": str(base[8]).splitlines(),
                }
            )

        incoming_status = str(raw_row[12]).strip() if len(raw_row) > 12 and raw_row[12] else ""
        existing_status = prior.get("application_status", "")
        app_status = incoming_status or existing_status or "NOT APPLIED ON YOUR BEHALF"

        merged_rows.append([*base, cover_letter, app_status])

    sheet.clear()
    sheet.update([headers, *merged_rows], value_input_option=ValueInputOption.user_entered)


def append_cover_letter_to_row(row: list, packet: dict) -> list:
    letter = packet.get("cover_letter") or generate_tailored_cover_letter(packet)
    return list(row) + [letter]
