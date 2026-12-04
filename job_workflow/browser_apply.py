from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def ensure_submission_columns(db_path: Path) -> None:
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
        cols = {row[1] for row in conn.execute("PRAGMA table_info(application_attempts)").fetchall()}
        if "applied_on_behalf" not in cols:
            conn.execute("ALTER TABLE application_attempts ADD COLUMN applied_on_behalf INTEGER NOT NULL DEFAULT 0")
        if "status_remark" not in cols:
            conn.execute("ALTER TABLE application_attempts ADD COLUMN status_remark TEXT")
        conn.commit()
    finally:
        conn.close()


def record_application_status(
    db_path: Path,
    casefile_id: str,
    company: str,
    title: str,
    canonical_url: str,
    status: str,
    applied_on_behalf: bool,
    detail: str,
) -> None:
    ensure_submission_columns(db_path)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    remark = (
        "APPLIED ON YOUR BEHALF: Application submitted to the job posting."
        if applied_on_behalf
        else f"NOT APPLIED ON YOUR BEHALF: {detail}"
    )
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            """
            INSERT INTO application_attempts (
                casefile_id, company, title, canonical_url, status, detail, updated_at, applied_on_behalf, status_remark
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(casefile_id) DO UPDATE SET
                company = excluded.company,
                title = excluded.title,
                canonical_url = excluded.canonical_url,
                status = excluded.status,
                detail = excluded.detail,
                updated_at = excluded.updated_at,
                applied_on_behalf = excluded.applied_on_behalf,
                status_remark = excluded.status_remark
            """,
            (
                casefile_id,
                company,
                title,
                canonical_url,
                status,
                detail,
                now,
                1 if applied_on_behalf else 0,
                remark,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def apply_to_job_packet(packet: dict[str, Any], db_path: Path, submit: bool = False) -> dict[str, Any]:
    cid = str(packet.get("casefile_id") or packet.get("id") or "unknown")
    company = str(packet.get("company") or "")
    title = str(packet.get("title") or "")
    url = str(packet.get("canonical_url") or packet.get("url") or "")

    if not submit:
        detail = "Dry-run mode only; no form submission was sent."
        record_application_status(
            db_path=db_path,
            casefile_id=cid,
            company=company,
            title=title,
            canonical_url=url,
            status="NOT_APPLIED_DRY_RUN",
            applied_on_behalf=False,
            detail=detail,
        )
        return {
            "casefile_id": cid,
            "applied_on_behalf": False,
            "status": "NOT_APPLIED_DRY_RUN",
            "remark": f"NOT APPLIED ON YOUR BEHALF: {detail}",
        }

    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except ImportError:
        detail = "Playwright is not installed in .venv; live browser submission did not run."
        record_application_status(
            db_path=db_path,
            casefile_id=cid,
            company=company,
            title=title,
            canonical_url=url,
            status="NOT_APPLIED_MISSING_PLAYWRIGHT",
            applied_on_behalf=False,
            detail=detail,
        )
        return {
            "casefile_id": cid,
            "applied_on_behalf": False,
            "status": "NOT_APPLIED_MISSING_PLAYWRIGHT",
            "remark": f"NOT APPLIED ON YOUR BEHALF: {detail}",
        }

    if not url.startswith("http"):
        detail = "Missing or invalid canonical_url."
        record_application_status(
            db_path=db_path,
            casefile_id=cid,
            company=company,
            title=title,
            canonical_url=url,
            status="NOT_APPLIED_INVALID_URL",
            applied_on_behalf=False,
            detail=detail,
        )
        return {
            "casefile_id": cid,
            "applied_on_behalf": False,
            "status": "NOT_APPLIED_INVALID_URL",
            "remark": f"NOT APPLIED ON YOUR BEHALF: {detail}",
        }

    letter = str(packet.get("cover_letter") or "")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            body_text = (page.inner_text("body") or "").lower()
            if "captcha" in body_text or "recaptcha" in body_text or "sign in" in body_text:
                detail = "Paused due to CAPTCHA or sign-in requirement; manual review required."
                record_application_status(
                    db_path=db_path,
                    casefile_id=cid,
                    company=company,
                    title=title,
                    canonical_url=url,
                    status="NOT_APPLIED_NEEDS_REVIEW",
                    applied_on_behalf=False,
                    detail=detail,
                )
                return {
                    "casefile_id": cid,
                    "applied_on_behalf": False,
                    "status": "NOT_APPLIED_NEEDS_REVIEW",
                    "remark": f"NOT APPLIED ON YOUR BEHALF: {detail}",
                }

            name_inputs = page.locator("input[name*='name' i], input[autocomplete='name' i]")
            if name_inputs.count() > 0:
                name_inputs.first.fill("Getamesay Assefa Zegeye")

            email_inputs = page.locator("input[type='email' i], input[name*='email' i]")
            if email_inputs.count() > 0:
                email_inputs.first.fill("getgad.uss@gmail.com")

            cl_areas = page.locator("textarea[name*='cover' i], textarea[id*='cover' i], textarea")
            if cl_areas.count() > 0 and letter:
                cl_areas.first.fill(letter)

            detail = "Form fields populated in browser; awaiting final user review/confirmation before submitting."
            record_application_status(
                db_path=db_path,
                casefile_id=cid,
                company=company,
                title=title,
                canonical_url=url,
                status="NOT_APPLIED_READY_FOR_REVIEW",
                applied_on_behalf=False,
                detail=detail,
            )
            return {
                "casefile_id": cid,
                "applied_on_behalf": False,
                "status": "NOT_APPLIED_READY_FOR_REVIEW",
                "remark": f"NOT APPLIED ON YOUR BEHALF: {detail}",
            }
        finally:
            browser.close()


def finalize_submission_after_review(
    casefile_id: str,
    company: str,
    title: str,
    canonical_url: str,
    db_path: Path,
    confirmed_by_user: bool = False,
    confirmation_detail: str = "User confirmed submission and confirmation page/state observed.",
) -> dict:
    if not confirmed_by_user:
        detail = "Final submission was not confirmed by user; form left unsubmitted."
        record_application_status(
            db_path=db_path,
            casefile_id=casefile_id,
            company=company,
            title=title,
            canonical_url=canonical_url,
            status="NOT_APPLIED_AWAITING_CONFIRMATION",
            applied_on_behalf=False,
            detail=detail,
        )
        return {
            "casefile_id": casefile_id,
            "applied_on_behalf": False,
            "status": "NOT_APPLIED_AWAITING_CONFIRMATION",
            "remark": f"NOT APPLIED ON YOUR BEHALF: {detail}",
        }

    record_application_status(
        db_path=db_path,
        casefile_id=casefile_id,
        company=company,
        title=title,
        canonical_url=canonical_url,
        status="APPLIED_ON_BEHALF",
        applied_on_behalf=True,
        detail=confirmation_detail,
    )
    return {
        "casefile_id": casefile_id,
        "applied_on_behalf": True,
        "status": "APPLIED_ON_BEHALF",
        "remark": f"APPLIED ON YOUR BEHALF: {confirmation_detail}",
    }
