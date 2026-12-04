from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from job_workflow.cover_letter import generate_tailored_cover_letter


def ensure_application_table(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS application_attempts (
                casefile_id TEXT PRIMARY KEY,
                company TEXT,
                title TEXT,
                canonical_url TEXT,
                status TEXT NOT NULL,
                detail TEXT,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def record_attempt(
    db_path: Path,
    casefile_id: str,
    company: str,
    title: str,
    canonical_url: str,
    status: str,
    detail: str,
) -> None:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            """
            INSERT INTO application_attempts (
                casefile_id, company, title, canonical_url, status, detail, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(casefile_id) DO UPDATE SET
                company = excluded.company,
                title = excluded.title,
                canonical_url = excluded.canonical_url,
                status = excluded.status,
                detail = excluded.detail,
                updated_at = excluded.updated_at
            """,
            (casefile_id, company, title, canonical_url, status, detail, now),
        )
        conn.commit()
    finally:
        conn.close()


def prepare_job_application(packet: dict[str, Any], out_root: Path) -> Path:
    cid = str(packet.get("casefile_id") or packet.get("id") or "unknown")
    job_dir = out_root / cid
    job_dir.mkdir(parents=True, exist_ok=True)

    letter = packet.get("cover_letter") or generate_tailored_cover_letter(packet)
    (job_dir / "cover_letter.txt").write_text(letter, encoding="utf-8")

    payload = {
        "casefile_id": cid,
        "company": packet.get("company"),
        "title": packet.get("title"),
        "location": packet.get("location"),
        "canonical_url": packet.get("canonical_url") or packet.get("url"),
        "applicant": {
            "full_name": "Getamesay Assefa Zegeye",
            "email": "getgad.uss@gmail.com",
        },
        "cover_letter": letter,
    }
    manifest_path = job_dir / "application.json"
    manifest_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return manifest_path
