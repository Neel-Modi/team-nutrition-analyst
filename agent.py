# Gemini agent that answers staff questions using the MCP server's tools.
# Usage:  python agent.py "Which athletes were under their protein target 3 or more days this week?"
import asyncio
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx2
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from mcp import Client, StdioServerParameters

from prompts import full_system_prompt

HERE = Path(__file__).parent
load_dotenv(HERE / ".env")

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
DB_PATH = os.getenv("NUTRITION_DB", str(HERE / "nutrition.db"))
LOG_DIR = HERE / "logs"
MAX_STEPS = 8      # model turns per question before giving up
MAX_RETRIES = 4    # retries on rate limit or server errors from Gemini
RETRY_CODES = (429, 500, 503)
# a dropped or timed out connection (the laptop going offline, wifi switching)
NETWORK_ERRORS = (httpx2.TransportError, ConnectionError)


def write_log(filename, entry):
    LOG_DIR.mkdir(exist_ok=True)
    entry = {"time": datetime.now().isoformat(timespec="seconds"), **entry}
    with open(LOG_DIR / filename, "a") as f:
        f.write(json.dumps(entry) + "\n")


def server_params():
    # the server runs as a subprocess and talks to us over stdin/stdout
    return StdioServerParameters(
        command=sys.executable,
        args=[str(HERE / "server.py")],
        env={"NUTRITION_DB": DB_PATH},
        cwd=str(HERE),
    )


def to_gemini_tools(mcp_tools):
    # MCP already gives a JSON schema for each tool, so Gemini can use it as is
    decls = [
        types.FunctionDeclaration(
            name=t.name,
            description=t.description,
            parameters_json_schema=t.input_schema,
        )
        for t in mcp_tools
    ]
    return [types.Tool(function_declarations=decls)]


def tool_result_to_dict(result):
    text = "\n".join(c.text for c in result.content if c.type == "text")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = {"result": text}
    if not isinstance(data, dict):
        data = {"result": data}
    if result.is_error:
        data = {"ok": False, "error": text}
    return data


def root_error(e):
    # errors raised inside the MCP client come wrapped in an ExceptionGroup
    while isinstance(e, BaseExceptionGroup) and e.exceptions:
        e = e.exceptions[0]
    return e


async def generate(client, contents, config, question):
    # retry with exponential backoff (4, 8, 16, 32 s) on rate limits, 5xx errors and dropped connections.
    # the free tier counts requests per minute, so about a minute of waiting covers a reset
    for attempt in range(MAX_RETRIES + 1):
        try:
            return await client.aio.models.generate_content(model=MODEL, contents=contents, config=config)
        except errors.APIError as e:
            if e.code in RETRY_CODES and attempt < MAX_RETRIES:
                wait = 2 ** (attempt + 2)
                write_log("errors.jsonl", {"question": question, "model": MODEL, "error": f"{e.code} {e.status}",
                                           "action": f"retry in {wait}s"})
                await asyncio.sleep(wait)
            else:
                raise
        except NETWORK_ERRORS as e:
            if attempt < MAX_RETRIES:
                wait = 2 ** (attempt + 2)
                write_log("errors.jsonl", {"question": question, "model": MODEL,
                                           "error": f"network {type(e).__name__}", "action": f"retry in {wait}s"})
                await asyncio.sleep(wait)
            else:
                raise


async def call_tool(session, name, args, question):
    start = time.perf_counter()
    try:
        result = await session.call_tool(name, args)
        data = tool_result_to_dict(result)
    except Exception as e:
        data = {"ok": False, "error": f"tool call failed: {e}"}
    ms = round((time.perf_counter() - start) * 1000)
    ok = data.get("ok", True)
    write_log("tool_calls.jsonl", {
        "question": question,
        "tool": name,
        "sql": args.get("sql"),
        "ms": ms,
        "ok": ok,
        "blocked": data.get("blocked", False),
        "rows": data.get("row_count"),
        "error": data.get("error"),
    })
    return data


async def ask(question):
    """Answers one question. Returns a dict with the answer text, the SQL that
    was run, and an error message if something failed."""
    out = {"question": question, "answer": None, "sql": [], "tool_calls": [], "error": None}

    if not os.getenv("GEMINI_API_KEY"):
        out["error"] = "GEMINI_API_KEY is not set. Add it to the .env file and restart."
        return out

    try:
        client = genai.Client()
        async with Client(server_params()) as session:
            tools = (await session.list_tools()).tools
            config = types.GenerateContentConfig(
                system_instruction=full_system_prompt(),
                tools=to_gemini_tools(tools),
            )
            contents = [types.Content(role="user", parts=[types.Part(text=question)])]

            for _ in range(MAX_STEPS):
                response = await generate(client, contents, config, question)
                calls = response.function_calls
                if not calls:
                    out["answer"] = (response.text or "").strip() or "The model returned an empty answer."
                    break

                # keep the model's whole turn (it carries Gemini's thought signatures)
                contents.append(response.candidates[0].content)
                parts = []
                for fc in calls:
                    args = dict(fc.args or {})
                    data = await call_tool(session, fc.name, args, question)
                    out["tool_calls"].append({"tool": fc.name, "args": args, "ok": data.get("ok", True),
                                              "blocked": data.get("blocked", False)})
                    if fc.name == "run_readonly_sql" and data.get("ok"):
                        out["sql"].append(args.get("sql"))
                    parts.append(types.Part.from_function_response(name=fc.name, response=data, id=fc.id))
                contents.append(types.Content(role="user", parts=parts))
            else:
                out["error"] = f"The agent did not finish within {MAX_STEPS} steps."

    except Exception as e:
        err = root_error(e)
        if isinstance(err, errors.APIError):
            out["error"] = f"The Gemini API returned an error ({err.code} {err.status}): {err.message}"
        elif isinstance(err, NETWORK_ERRORS):
            out["error"] = f"Lost the connection to Gemini after {MAX_RETRIES} retries ({type(err).__name__}). Check the internet and try again."
        else:
            out["error"] = f"Something went wrong while answering: {type(err).__name__}: {err}"

    if out["error"]:
        write_log("errors.jsonl", {"question": question, "model": MODEL, "error": out["error"]})
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print('usage: python agent.py "your question"')
        sys.exit(1)
    result = asyncio.run(ask(" ".join(sys.argv[1:])))
    if result["error"]:
        print("Error:", result["error"])
    else:
        print(result["answer"])
    for sql in result["sql"]:
        print("\nSQL:\n" + sql)
