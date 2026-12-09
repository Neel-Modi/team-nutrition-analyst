# SQL guard for the run_readonly_sql tool.
# Layer 1: check_sql only lets one plain SELECT through.
# Layer 2: run_query opens the database read-only, so even a query that got
# past layer 1 could not write.
import re
import sqlite3
from pathlib import Path

MAX_ROWS = 200

# words that should never appear in a read-only query. "replace" also blocks
# the replace() string function, which is fine for this project.
BLOCKED_WORDS = [
    "insert", "update", "delete", "drop", "alter", "create", "replace",
    "attach", "detach", "pragma", "vacuum", "reindex", "truncate",
    "grant", "revoke", "load_extension",
]


def check_sql(sql):
    """Returns (ok, reason). ok is True only for a single SELECT statement."""
    if not sql or not sql.strip():
        return False, "empty query"
    q = sql.strip()
    if q.endswith(";"):
        q = q[:-1].strip()

    # string literals can contain any text, so blank them out before the
    # checks (WHERE items LIKE '%drop%' should still pass). An unclosed quote
    # is left as is, so anything after it still gets checked.
    no_strings = re.sub(r"'(?:[^']|'')*'", "''", q)
    lowered = no_strings.lower()

    if "--" in lowered or "/*" in lowered:
        return False, "comments are not allowed"
    if ";" in lowered:
        return False, "only one statement is allowed"
    if not (lowered.startswith("select") or lowered.startswith("with")):
        return False, "query must start with SELECT"
    for word in BLOCKED_WORDS:
        if re.search(r"\b" + word + r"\b", lowered):
            return False, f"'{word.upper()}' is not allowed in a read-only query"
    return True, "ok"


def run_query(db_path, sql, max_rows=MAX_ROWS):
    """Runs a query that already passed check_sql. Returns columns, rows and
    whether the result was cut off at max_rows."""
    ok, reason = check_sql(sql)
    if not ok:
        raise ValueError(f"blocked by SQL guard: {reason}")
    # as_uri() escapes spaces in the path (the course folder has them)
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        cur = conn.execute(sql.strip().rstrip(";"))
        columns = [c[0] for c in cur.description] if cur.description else []
        rows = cur.fetchmany(max_rows + 1)
    finally:
        conn.close()
    truncated = len(rows) > max_rows
    return columns, [list(r) for r in rows[:max_rows]], truncated
