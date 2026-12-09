# Checks that agent.generate retries a dropped connection. No API key needed.
# Usage (from the project folder):  python eval/test_retry.py
import asyncio
import sys
from pathlib import Path

import httpx2

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))

import agent  # noqa: E402


class FakeModels:
    def __init__(self, fail_times):
        self.fail_times = fail_times
        self.calls = 0

    async def generate_content(self, **kwargs):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise httpx2.ReadError("connection dropped")
        return "answer"


class FakeClient:
    def __init__(self, fail_times):
        self.aio = type("Aio", (), {})()
        self.aio.models = FakeModels(fail_times)


async def no_wait(seconds):
    pass


async def main():
    agent.asyncio.sleep = no_wait
    agent.LOG_DIR = HERE / "_retry_test_logs"
    failures = 0

    client = FakeClient(fail_times=2)
    result = await agent.generate(client, [], None, "test")
    print(f"two drops then success: {result!r} after {client.aio.models.calls} calls")
    failures += result != "answer" or client.aio.models.calls != 3

    client = FakeClient(fail_times=99)
    try:
        await agent.generate(client, [], None, "test")
        print("never stops dropping: no error raised")
        failures += 1
    except httpx2.ReadError:
        print(f"never stops dropping: gives up after {client.aio.models.calls} calls")
        failures += client.aio.models.calls != agent.MAX_RETRIES + 1

    for f in agent.LOG_DIR.glob("*"):
        f.unlink()
    agent.LOG_DIR.rmdir()
    print("\nRETRY TEST PASSED" if not failures else f"\n{failures} RETRY CHECK(S) FAILED")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    asyncio.run(main())
