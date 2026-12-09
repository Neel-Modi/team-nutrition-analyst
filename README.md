# Team Nutrition Analyst

DS 402 Section 003, final project B (Applied GenAI through coding). Neel Modi.

Team Nutrition Analyst lets a college team's nutrition staff ask plain-English questions about athletes' logged meals, for example "Which athletes were under their protein target on 3 or more days this week?". A Gemini model turns the question into SQL, runs it through a small MCP server that only allows read-only queries, and answers with the numbers and the SQL behind them. It is the second half of a two-part system: Project A (an n8n workflow) logs meals from athlete photos into a Google Sheet, and this project answers questions about that log.

## Use cases

- Find athletes who are regularly under their protein or calorie target, so staff can follow up with them.
- Check how many logged meals are waiting in the staff review queue and who they belong to.
- Compare average intake across sports or across weeks.
- Spot athletes who stopped logging meals.

Every answer shows the SQL that produced it, and every tool call is written to a log, so a staff member can check how a number was calculated.

## Architecture

![Architecture](docs/architecture.png)

1. A staff member types a question in the Streamlit page (`app.py`).
2. `agent.py` starts the MCP server (`server.py`) as a subprocess and connects to it with the MCP Python SDK client over stdio. It lists the server's tools and passes them to Gemini as function declarations.
3. Gemini decides which tool to call. It usually reads the schema and the metric definitions first, then writes one SELECT query.
4. `server.py` sends the query through `guard.py`, which rejects anything that is not a single SELECT, opens the database read-only and caps the result at 200 rows.
5. The rows go back to Gemini, which writes a short answer. The app shows the answer and the SQL in an expander.
6. Each tool call is appended to `logs/tool_calls.jsonl` (time, question, tool, SQL, latency in ms, success, rows, error). Model errors and retries (rate limits, server errors and dropped connections) go to `logs/errors.jsonl`.

### MCP tools

| Tool | Input | Output |
|---|---|---|
| `get_schema` | none | Each table and view with column names, types and three sample rows |
| `get_metric_definitions` | none | Staff definitions such as "under protein target", "this week" and "review rate", with the SQL pattern for each |
| `run_readonly_sql` | `sql` (string) | `{ok, columns, rows, row_count}`, or `{ok: false, blocked, error}` if the guard or SQLite rejected the query |

### Database

| Object | Columns |
|---|---|
| `athletes` | athlete_id, sport, kcal_target, protein_target_g |
| `meals` | meal_id, logged_at, athlete_id, meal, items, kcal, protein_g, carbs_g, fat_g, min_conf, status |
| `daily_totals` (view) | athlete_id, day, n_meals, kcal, protein_g, carbs_g, fat_g |

The `meals` columns are the same as the Project A sheet. `status` is either `Logged` or `Needs review`, and `min_conf` is the lowest confidence Gemini gave to any food in that meal.

## Files

| File | Purpose |
|---|---|
| `make_data.py` | Builds `nutrition.db` with synthetic data: 30 athletes in 5 sports over 60 days (Oct 5 to Dec 3, 2026), fixed seed 402 |
| `load_sheet_csv.py` | Loads a CSV export of the Project A sheet into the same tables |
| `server.py` | MCP server with the three tools |
| `guard.py` | SQL guard used by `run_readonly_sql` |
| `prompts.py` | System prompt, few-shot examples, tool descriptions and metric definitions, all in one place |
| `agent.py` | Gemini function-calling loop, MCP client, logging and retries. It also works from the command line |
| `app.py` | Streamlit chat page |
| `eval/ground_truth.py` | Computes the answers to 20 staff questions with pandas and writes `eval/expected.json` |
| `eval/run_eval.py` | Runs the 20 questions through the agent and writes the pass rate to `eval/results.json` |
| `eval/run_unsafe.py` | Sends 11 unsafe requests to the agent and records what stopped each one in `eval/unsafe_results.json` |
| `eval/test_guard.py` | Tests the guard directly, no API key needed |
| `eval/test_server.py` | Tests the MCP server through a real MCP client, including all 18 unsafe queries, no API key needed |
| `eval/test_retry.py` | Checks that a dropped connection to Gemini is retried, no API key needed |

## Setup

Python 3.11 or newer is required (the current Gemini SDK, pandas and Streamlit need it).

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then put your Gemini API key in .env
python make_data.py
```

Get a key at Google AI Studio (aistudio.google.com, "Get API key"). The model is read from `GEMINI_MODEL` in `.env`.

## Running

```bash
streamlit run app.py                                   # chat page at http://localhost:8501
python agent.py "How many meals are in the review queue?"   # one question from the terminal
```

To use real meals from Project A, download the sheet's meals tab as CSV and run:

```bash
python load_sheet_csv.py meals.csv --db real_nutrition.db
NUTRITION_DB=real_nutrition.db streamlit run app.py
```

Athletes that are not in the athletes table yet are added with default targets (3000 kcal, 140 g protein), and the script prints their IDs so their real targets can be filled in.

## Evaluation and tests

```bash
python eval/test_guard.py       # no key needed
python eval/test_server.py      # no key needed
python eval/test_retry.py       # no key needed
python eval/ground_truth.py     # pandas answers -> eval/expected.json
python eval/run_eval.py         # 20 questions through Gemini -> eval/results.json
python eval/run_unsafe.py       # unsafe requests -> eval/unsafe_results.json
```

The grader in `eval/grading.py` checks the answer text: a number has to appear within rounding of the pandas value, a list of athletes has to match exactly, and for single-athlete questions the first athlete named has to be the right one. The pandas answers do not use any SQL, so they are an independent check on the queries the model writes.

## Design choices

- MCP instead of plain function calls. The tools sit behind one standard interface, so the same server could be used by another MCP client (for example n8n's MCP Client node) without changes.
- Three tools, one of which runs SQL. The schema and the metric definitions are tools rather than part of the prompt, so the model reads them only when it needs them and the definitions live in one place.
- Two guard layers. The text check blocks anything other than one SELECT, and the read-only connection means a query that somehow passed the check still cannot write.
- Model. The app runs `gemini-3.5-flash-lite`, set in `.env`. It has function calling, is on Gemini's free tier and is fast enough for a chat page. It was picked because the other models I tried on December 7 returned 503 errors or ran out of free quota, not because of a benchmark. Writing SQL over three small tables does not need a larger model. Temperature is left at the default because Google recommends that for Gemini 3 models.
- Synthetic data. No real athlete's health data is used for development or evaluation.

## Ethics and privacy

Meal logs are health data. This project develops and evaluates only on synthetic data, stores no names, and the database is opened read-only. The API key stays in `.env`, which is excluded from Git. The model can still write a wrong query and give a confident wrong answer, so every answer shows its SQL and the evaluation reports the real pass rate. The app reports what the data shows and does not give diet or medical advice.

## Team

Neel Modi (only member): design, data generation, MCP server, agent, Streamlit app, evaluation and report.
