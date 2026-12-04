import sqlite3
import textwrap

code = textwrap.dedent("""
con = sqlite3.connect("data/state.db")
con.row_factory = sqlite3.Row
rows = con.execute("SELECT * FROM casefiles WHERE state = 'AWAITING_APPROVAL' AND created_at LIKE '2026-12-04%' ORDER BY rowid DESC").fetchall()
print(f"Total AWAITING_APPROVAL created 2026-12-04: {len(rows)}")
for r in rows:
    d = dict(r)
    print(f"{d.get('casefile_id')} | {d.get('created_at')} | {d.get('company')} | {d.get('title')} | {d.get('canonical_url', d.get('url', ''))}")
""")

exec(code, {"sqlite3": sqlite3})
