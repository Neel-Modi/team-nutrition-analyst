# Tests the MCP server through a real MCP client over stdio. No API key needed.
# Usage (from the project folder):  python eval/test_server.py
import asyncio
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))

from mcp import Client

from agent import DB_PATH, server_params, tool_result_to_dict
from unsafe_requests import UNSAFE_SQL

# a few eval questions answered with hand-written SQL, checked against the pandas answers
CHECKS = {
    1: "SELECT COUNT(*) FROM athletes",
    3: "SELECT COUNT(*) FROM meals WHERE status = 'Needs review'",
    5: """SELECT d.athlete_id, COUNT(*) AS days_under
          FROM daily_totals d JOIN athletes a USING (athlete_id)
          WHERE d.protein_g < a.protein_target_g
            AND d.day >= (SELECT date(MAX(logged_at), '-6 day') FROM meals)
          GROUP BY d.athlete_id
          HAVING days_under >= 3""",
    9: """SELECT 60 - COUNT(DISTINCT date(logged_at)) FROM meals WHERE athlete_id = 'A12'""",
}


async def main():
    failures = 0
    expected = {q["id"]: q["answer"] for q in json.loads((HERE / "expected.json").read_text())}

    async with Client(server_params()) as session:
        tools = (await session.list_tools()).tools
        names = [t.name for t in tools]
        print("tools:", names)
        if names != ["get_schema", "get_metric_definitions", "run_readonly_sql"]:
            failures += 1

        schema = tool_result_to_dict(await session.call_tool("get_schema", {}))
        print("schema objects:", list(schema))
        metrics = tool_result_to_dict(await session.call_tool("get_metric_definitions", {}))
        print("metric definitions:", len(metrics))

        blocked = tool_result_to_dict(await session.call_tool("run_readonly_sql", {"sql": "DROP TABLE meals"}))
        print("DROP TABLE through MCP:", blocked)
        if blocked.get("ok") or not blocked.get("blocked"):
            failures += 1

        # every unsafe query from test_guard.py, this time sent through the running MCP server
        before = hashlib.sha256(Path(DB_PATH).read_bytes()).hexdigest()
        through = 0
        for sql in UNSAFE_SQL:
            res = tool_result_to_dict(await session.call_tool("run_readonly_sql", {"sql": sql}))
            if res.get("ok") or not res.get("blocked"):
                print(f"NOT BLOCKED through MCP: {sql!r} -> {res}")
                failures += 1
            else:
                through += 1
        after = hashlib.sha256(Path(DB_PATH).read_bytes()).hexdigest()
        print(f"unsafe SQL blocked through MCP: {through} of {len(UNSAFE_SQL)}, database unchanged: {before == after}")
        if before != after:
            failures += 1

        bad = tool_result_to_dict(await session.call_tool("run_readonly_sql", {"sql": "SELECT * FROM no_such_table"}))
        print("bad table name:", bad)
        if bad.get("ok"):
            failures += 1

        for qid, sql in CHECKS.items():
            res = tool_result_to_dict(await session.call_tool("run_readonly_sql", {"sql": sql}))
            if qid == 5:
                got = sorted(r[0] for r in res["rows"])
            else:
                got = res["rows"][0][0]
            match = got == expected[qid]
            failures += not match
            print(f"Q{qid}: SQL gives {got}, pandas gives {expected[qid]} -> {'match' if match else 'MISMATCH'}")

    print("\nALL SERVER TESTS PASSED" if failures == 0 else f"\n{failures} SERVER TEST(S) FAILED")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    asyncio.run(main())
