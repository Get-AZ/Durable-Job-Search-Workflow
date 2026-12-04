import sqlite3
import textwrap

code = textwrap.dedent("""
con = sqlite3.connect("data/state.db")
con.row_factory = sqlite3.Row
print("--- Latest casefiles (any state) ---")
for r in con.execute("SELECT casefile_id, state, company, title, created_at FROM casefiles ORDER BY rowid DESC LIMIT 5"):
    print(dict(r))
print("\\n--- Latest step_ledger ---")
for r in con.execute("SELECT * FROM step_ledger ORDER BY rowid DESC LIMIT 5"):
    print(dict(r))
""")

exec(code, {"sqlite3": sqlite3})
