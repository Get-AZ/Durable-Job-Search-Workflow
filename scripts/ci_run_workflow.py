import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
PY = sys.executable


def run_cmd(args: list[str], check: bool = True) -> subprocess.CompletedProcess:
    print("+", " ".join(args), flush=True)
    return subprocess.run(args, cwd=str(ROOT), check=check)


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    now_utc = datetime.now(timezone.utc)
    run_id = f"gha-{now_utc.strftime('%Y%m%d-%H%M%S')}"
    lookback_utc = (now_utc - timedelta(hours=26)).strftime("%Y-%m-%dT%H:%M:%SZ")

    sources_file = DATA_DIR / "sources.json"
    if sources_file.exists():
        run_cmd([
            PY, "-m", "job_workflow.cli", "--data-dir", "data",
            "run-sources",
            "--sources-file", "data/sources.json",
            "--run-id", f"{run_id}-src",
            "--keywords", "AI,Agent,LLM,Python,Backend,Systems,Platform,Infrastructure",
        ])
    else:
        print("WARNING: data/sources.json not found; skipping run-sources.")

    db_path = DATA_DIR / "state.db"
    if db_path.exists():
        conn = sqlite3.connect(str(db_path))
        try:
            approve_sql = """
                SELECT casefile_id
                FROM casefiles
                WHERE state = ?
                  AND created_at >= ?
                  AND (
                      lower(title) LIKE ? OR lower(title) LIKE ? OR lower(title) LIKE ?
                      OR lower(title) LIKE ? OR lower(title) LIKE ? OR lower(title) LIKE ?
                      OR lower(title) LIKE ? OR lower(title) LIKE ? OR lower(title) LIKE ?
                      OR lower(title) LIKE ?
                  )
            """
            approve_params = (
                "AWAITING_APPROVAL",
                lookback_utc,
                "%engineer%", "%ai%", "%ml%", "%machine learning%", "%llm%",
                "%agent%", "%backend%", "%platform%", "%infrastructure%", "%systems%",
            )
            approve_ids = [r[0] for r in conn.execute(approve_sql, approve_params).fetchall()]

            for cid in approve_ids:
                run_cmd([
                    PY, "-m", "job_workflow.cli", "--data-dir", "data",
                    "approve",
                    "--casefile-id", cid,
                    "--notes", f"Auto-approved qualifying title & keyword match ({run_id})",
                ])
            print(f"Auto-approved {len(approve_ids)} newly discovered qualifying job(s).")

            reject_ids = [
                r[0]
                for r in conn.execute(
                    "SELECT casefile_id FROM casefiles WHERE state = ?",
                    ("AWAITING_APPROVAL",),
                ).fetchall()
            ]
            for cid in reject_ids:
                run_cmd([
                    PY, "-m", "job_workflow.cli", "--data-dir", "data",
                    "reject",
                    "--casefile-id", cid,
                    "--notes", f"Auto-rejected non-qualifying title ({run_id})",
                ])
            print(f"Auto-rejected {len(reject_ids)} non-qualifying waiting job(s).")
        finally:
            conn.close()

    run_cmd([PY, "-m", "job_workflow.cli", "--data-dir", "data", "export-approved", "--format", "json", "--output", "data/approved_packets.json"])
    run_cmd([PY, "-m", "job_workflow.cli", "--data-dir", "data", "export-approved", "--format", "md", "--output", "data/approved_digest.md"])
    run_cmd([PY, "-m", "job_workflow.cli", "--data-dir", "data", "prepare-applications"])

    sa_sync = ROOT / "push_auto_approved_sa.py"
    if sa_sync.exists():
        run_cmd([PY, str(sa_sync)])

    if os.getenv("SMTP_USER") and os.getenv("SMTP_APP_PASSWORD"):
        recipient = os.getenv("NOTIFY_RECIPIENT", "getgad.uss@gmail.com")
        run_cmd([PY, "-m", "job_workflow.cli", "--data-dir", "data", "notify-approved", "--to", recipient])
    else:
        print("WARNING: notify-approved skipped (SMTP_USER or SMTP_APP_PASSWORD not set).")


if __name__ == "__main__":
    main()
