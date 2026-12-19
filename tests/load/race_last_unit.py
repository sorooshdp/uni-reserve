"""QAS-3 / AC-5.1 / ADR-001 §6: 200 concurrent requests race for the last free GPU.

A real API server with 2 worker processes (= 2 instances sharing one database) is started;
200 different users each request 1 GPU on a node where 7 of 8 GPUs are already booked.

Response measure (quality-attribute-scenarios.md QAS-3): exactly one 201, all others
409 CAPACITY_EXCEEDED, no 5xx, INV-1 holds; repeated RACE_RUNS times (50 for the M02
evidence, 5 in CI). Set RACE_REPORT=<path> to store the per-run results as JSON.
"""

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select

from scripts import seed
from tests import support

pytestmark = pytest.mark.load

RUNS = int(os.environ.get("RACE_RUNS", "1"))
CONCURRENCY = int(os.environ.get("RACE_CONCURRENCY", "200"))
NODE = str(seed.RESOURCES[0]["id"])  # GPU-01, capacity 8


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server():
    support.migrate_fresh_database()
    port = _free_port()
    # Two worker processes = two API instances sharing one database.
    args = f"-m uvicorn app.main:app --host 127.0.0.1 --port {port} --workers 2 --log-level warning"
    proc = subprocess.Popen(
        [sys.executable, *args.split()],
        cwd=support.ROOT,
        env={**os.environ, "UNIRESERVE_LOG_LEVEL": "WARNING"},
    )
    base = f"http://127.0.0.1:{port}/api/v1"
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"{base}/health", timeout=1).json()["status"] == "ok":
                break
        except (httpx.HTTPError, ValueError):
            time.sleep(0.2)
    else:
        proc.terminate()
        pytest.fail("API server did not start")
    yield base
    proc.terminate()
    proc.wait(timeout=10)


def _slot() -> tuple[str, str]:
    now = datetime.now(UTC)
    start = (now + timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
    return start.isoformat(), (start + timedelta(hours=1)).isoformat()


async def _race(base: str) -> tuple[Counter, float]:
    start, end = _slot()
    body = {"resourceId": NODE, "start": start, "end": end, "quantity": 1}
    async with httpx.AsyncClient(
        timeout=60, limits=httpx.Limits(max_connections=CONCURRENCY)
    ) as client:
        # 7 of 8 GPUs are taken
        setup = await client.post(
            f"{base}/bookings",
            json={**body, "quantity": 7},
            headers={**support.auth(seed.BOB), **support.idem()},
        )
        assert setup.status_code == 201, setup.text
        users = [str(uuid.uuid4()) for _ in range(CONCURRENCY)]
        headers = [{**support.auth(u, base_role="STAFF"), **support.idem()} for u in users]
        # First request per user creates the user row; do it before the race starts so the
        # race measures booking contention only.
        await asyncio.gather(*(client.get(f"{base}/users/me", headers=h) for h in headers))
        t0 = time.perf_counter()
        responses = await asyncio.gather(
            *(client.post(f"{base}/bookings", json=body, headers=h) for h in headers)
        )
        elapsed = time.perf_counter() - t0
    outcomes = Counter(
        f"{r.status_code} {r.json().get('code', r.json().get('state'))}" for r in responses
    )
    return outcomes, elapsed


def _active_gpus() -> int:
    from services.booking.models import Booking
    from services.platform.db import session_factory

    with session_factory()() as s:
        return s.scalar(
            select(func.coalesce(func.sum(Booking.quantity), 0)).where(
                Booking.resource_id == uuid.UUID(NODE),
                Booking.state.in_(("PENDING", "CONFIRMED", "CHECKED_IN")),
            )
        )


def test_race_for_the_last_gpu(server):
    results = []
    for run in range(1, RUNS + 1):
        support.reset_data()
        outcomes, elapsed = asyncio.run(_race(server))
        gpus = _active_gpus()
        results.append(
            {"run": run, "outcomes": dict(outcomes), "seconds": round(elapsed, 3), "gpus": gpus}
        )
        print(f"run {run}: {dict(outcomes)} in {elapsed:.2f}s, active GPUs {gpus}")
        assert outcomes["201 CONFIRMED"] == 1, outcomes
        assert outcomes["409 CAPACITY_EXCEEDED"] == CONCURRENCY - 1, outcomes
        assert gpus == 8  # INV-1
    if report := os.environ.get("RACE_REPORT"):
        Path(report).parent.mkdir(parents=True, exist_ok=True)
        Path(report).write_text(
            json.dumps(
                {
                    "scenario": "QAS-3",
                    "concurrency": CONCURRENCY,
                    "apiWorkers": 2,
                    "runs": results,
                    "recordedAt": datetime.now(UTC).isoformat(),
                },
                indent=2,
            )
        )
