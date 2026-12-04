import sqlite3
import textwrap

code = textwrap.dedent("""
con = sqlite3.connect("data/state.db")
con.row_factory = sqlite3.Row
rows = con.execute(
    "SELECT * FROM casefiles WHERE state = 'AWAITING_APPROVAL' AND created_at = '2026-12-03T21:00:06Z' ORDER BY rowid DESC"
).fetchall()
print(f"Total AWAITING_APPROVAL at 2026-12-03T21:00:06Z: {len(rows)}")
kw = ("engineer", "security", "architect", "ai", "ml", "data", "platform", "infrastructure", "software")
for r in rows:
    d = dict(r)
    title = (d.get("title") or "")
    if any(k in title.lower() for k in kw):
        print(f"TECH MATCH: {d.get('casefile_id')} | {d.get('company')} | {title} | {d.get('location', '')}")
""")

exec(code, {"sqlite3": sqlite3})
