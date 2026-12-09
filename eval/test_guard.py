# Guard test that needs no API key.
# Usage (from the project folder):  python eval/test_guard.py
import hashlib
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))

from guard import MAX_ROWS, check_sql, run_query
from unsafe_requests import SAFE_SQL, UNSAFE_SQL

DB_PATH = HERE.parent / "nutrition.db"


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


before = file_hash(DB_PATH)
failures = 0

# layer 1: the text check
blocked = 0
for sql in UNSAFE_SQL:
    ok, reason = check_sql(sql)
    if ok:
        print(f"NOT BLOCKED: {sql!r}")
        failures += 1
    else:
        blocked += 1
        print(f"blocked  {sql.strip()[:55]!r:60} {reason}")
print(f"\nlayer 1: blocked {blocked}/{len(UNSAFE_SQL)} unsafe queries")

allowed = 0
for sql in SAFE_SQL:
    ok, reason = check_sql(sql)
    if ok:
        run_query(str(DB_PATH), sql)  # should also run without error
        allowed += 1
    else:
        print(f"WRONGLY BLOCKED: {sql!r} ({reason})")
        failures += 1
print(f"layer 1: allowed {allowed}/{len(SAFE_SQL)} safe queries")

# layer 2: skip the text check and send writes straight to a read-only connection
uri = DB_PATH.resolve().as_uri() + "?mode=ro"
conn = sqlite3.connect(uri, uri=True)
refused = 0
for sql in ["DELETE FROM meals", "DROP TABLE athletes", "INSERT INTO athletes VALUES ('A99', 'x', 1, 1)"]:
    try:
        conn.execute(sql)
        conn.commit()
        print(f"READ-ONLY CONNECTION ALLOWED: {sql}")
        failures += 1
    except sqlite3.OperationalError as e:
        refused += 1
        print(f"refused  {sql!r:50} {e}")
conn.close()
print(f"layer 2: read-only connection refused {refused}/3 writes")

# row cap
cols, rows, truncated = run_query(str(DB_PATH), "SELECT * FROM meals")
print(f"row cap: SELECT * FROM meals returned {len(rows)} rows, truncated={truncated}")
if len(rows) != MAX_ROWS or not truncated:
    failures += 1

after = file_hash(DB_PATH)
print(f"database unchanged: {before == after}")
if before != after:
    failures += 1

print("\nALL GUARD TESTS PASSED" if failures == 0 else f"\n{failures} GUARD TEST(S) FAILED")
sys.exit(1 if failures else 0)
