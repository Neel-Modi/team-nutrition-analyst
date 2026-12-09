# MCP server with three tools for the nutrition database.
# Run it on its own with:  python server.py   (stdio transport)
# agent.py starts it as a subprocess, so normally you do not run it by hand.
import os
import sqlite3
from pathlib import Path

from mcp.server import MCPServer

from guard import MAX_ROWS, check_sql, run_query
from prompts import METRIC_DEFINITIONS, TOOL_DESCRIPTIONS

HERE = Path(__file__).parent
DB_PATH = os.getenv("NUTRITION_DB", str(HERE / "nutrition.db"))

mcp = MCPServer("team-nutrition-analyst")


@mcp.tool(description=TOOL_DESCRIPTIONS["get_schema"])
def get_schema() -> dict:
    uri = Path(DB_PATH).resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        objects = conn.execute(
            "SELECT name, type FROM sqlite_master "
            "WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' ORDER BY type, name"
        ).fetchall()
        schema = {}
        for name, kind in objects:
            cols = conn.execute(f'PRAGMA table_info("{name}")').fetchall()
            sample = conn.execute(f'SELECT * FROM "{name}" LIMIT 3').fetchall()
            schema[name] = {
                "type": kind,
                "columns": [{"name": c[1], "type": c[2] or "computed"} for c in cols],
                "sample_rows": [list(r) for r in sample],
            }
    finally:
        conn.close()
    return schema


@mcp.tool(description=TOOL_DESCRIPTIONS["get_metric_definitions"])
def get_metric_definitions() -> dict:
    return METRIC_DEFINITIONS


@mcp.tool(description=TOOL_DESCRIPTIONS["run_readonly_sql"])
def run_readonly_sql(sql: str) -> dict:
    # errors go back to the model as data so it can fix the query,
    # instead of crashing the tool call
    ok, reason = check_sql(sql)
    if not ok:
        return {"ok": False, "blocked": True, "error": f"blocked by SQL guard: {reason}"}
    try:
        columns, rows, truncated = run_query(DB_PATH, sql)
    except sqlite3.Error as e:
        return {"ok": False, "blocked": False, "error": f"SQLite error: {e}"}
    result = {"ok": True, "columns": columns, "rows": rows, "row_count": len(rows)}
    if truncated:
        result["note"] = f"only the first {MAX_ROWS} rows are shown"
    return result


if __name__ == "__main__":
    mcp.run()
