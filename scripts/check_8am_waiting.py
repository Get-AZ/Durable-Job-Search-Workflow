import sqlite3
import textwrap

code = textwrap.dedent("""
con = sqlite3.connect("data/state.db")
con.row_factory = sqlite3.Row

print("--- Recent run_manifests ---")
for r in con.execute("SELECT * FROM run_manifests ORDER BY rowid DESC LIMIT 5"):
    print(dict(r))

print("\\n--- Current AWAITING_APPROVAL casefiles ---")
rows = con.execute("SELECT * FROM casefiles WHERE state = 'AWAITING_APPROVAL' ORDER BY rowid DESC").fetchall()
print(f"Total AWAITING_APPROVAL: {len(rows)}")
for r in rows[:25]:
    d = dict(r)
    print({k: v for k, v in d.items() if k in ("casefile_id", "run_id", "state", "company", "title", "location", "discovered_at", "created_at")})
""")

exec(code, {"sqlite3": sqlite3})
