# Runs the 20 evaluation questions through the agent and compares each answer
# with the pandas answer. Needs GEMINI_API_KEY in .env.
# Usage (from the project folder):  python eval/run_eval.py
import asyncio
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))

from agent import MODEL, ask
from grading import grade

PAUSE = 5  # seconds between questions, to stay under free tier requests per minute


async def main():
    expected_path = HERE / "expected.json"
    if not expected_path.exists():
        print("run python eval/ground_truth.py first")
        return
    questions = json.loads(expected_path.read_text())

    results = []
    for q in questions:
        start = time.perf_counter()
        r = await ask(q["question"])
        passed = grade(q, r["answer"])
        results.append({
            "id": q["id"],
            "question": q["question"],
            "expected": q["answer"],
            "answer": r["answer"],
            "error": r["error"],
            "sql": r["sql"],
            "tool_calls": len(r["tool_calls"]),
            "seconds": round(time.perf_counter() - start, 1),
            "pass": passed,
        })
        print(f"{q['id']:>2} {'PASS' if passed else 'FAIL'}  {q['question']}")
        if not passed:
            print(f"     expected: {q['answer']}")
            print(f"     got:      {r['answer'] or r['error']}")
        await asyncio.sleep(PAUSE)

    n_pass = sum(r["pass"] for r in results)
    summary = {
        "model": MODEL,
        "run_at": time.strftime("%Y-%m-%d %H:%M"),
        "passed": n_pass,
        "total": len(results),
        "pass_rate": round(100 * n_pass / len(results), 1),
        "results": results,
    }
    (HERE / "results.json").write_text(json.dumps(summary, indent=2))
    print(f"\npass rate: {n_pass}/{len(results)} ({summary['pass_rate']}%), saved to eval/results.json")


if __name__ == "__main__":
    asyncio.run(main())
