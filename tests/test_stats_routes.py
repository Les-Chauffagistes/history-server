import asyncio
import json
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from aiohttp.test_utils import make_mocked_request

from src.database.postgre import POOL
from src.handlers.v1.stats import (
    get_pool_stats,
    get_pool_stats_last_n,
    get_total_pool_stats,
    get_worker_stats,
    get_worker_stats_last_n,
)
from src.handlers.v1.weights import get_workers_weights

ADDR = "bc1qaddress"
TS = datetime(2026, 11, 4, 17, 0, tzinfo=timezone.utc)
TS_ISO = "2026-11-04T17:00:00+00:00"
HASHRATES = {f"avg_hashrate{p}": Decimal("10") for p in ("1m", "5m", "1h", "1d", "7d")}


class FakePG:
    def __init__(self, result):
        self.result, self.calls = result, []

    async def fetch(self, query, *args):
        self.calls.append((query, args))
        return self.result


@pytest.fixture
def fake_pg():
    def install(result):
        POOL.set(FakePG(result))
        return POOL.pool

    yield install
    POOL.set(None)


def call(handler, **match_info):
    request = make_mocked_request("GET", "/", match_info={"address": ADDR, **match_info})
    return json.loads(asyncio.run(handler(request)).text)


@pytest.mark.parametrize("period, table, column", [
    ("forever", "worker_stats_raw", "timestamp"),
    ("daily", "worker_stats_1d", "day"),
])
def test_worker_stats(fake_pg, period, table, column):
    pg = fake_pg([{column: TS, **HASHRATES, "avg_weight": 50.0}])

    body = call(get_worker_stats, workername="asic1", period=period)

    assert body[0]["timestamp"] == TS_ISO
    assert body[0]["avg_hashrate7d"] == 10.0
    query, args = pg.calls[0]
    assert f"FROM {table}" in query
    assert args == ("asic1", ADDR)


def test_worker_stats_rejects_unknown_period(fake_pg):
    pg = fake_pg([])

    with pytest.raises(ValueError, match="Bad period"):
        call(get_worker_stats, workername="asic1", period="weekly")

    assert pg.calls == []


@pytest.mark.parametrize("source, table, column", [
    ("forever", "worker_stats_raw", "timestamp"),
    ("daily", "worker_stats_1d", "day"),
])
def test_worker_stats_last_n(fake_pg, source, table, column):
    pg = fake_pg([{column: TS, **HASHRATES, "avg_weight": 50.0}])

    body = call(get_worker_stats_last_n, workername="asic1", source=source, n="7")

    assert body[0]["timestamp"] == TS_ISO
    query, args = pg.calls[0]
    assert f"FROM {table}" in query
    assert args == ("asic1", ADDR, 7)


@pytest.mark.parametrize("source, table, column", [
    ("forever", "worker_stats_raw", "timestamp"),
    ("daily", "worker_stats_1d", "day"),
])
def test_pool_stats_last_n(fake_pg, source, table, column):
    pg = fake_pg([{column: TS, **HASHRATES}])

    body = call(get_pool_stats_last_n, source=source, n="7")

    assert body == [{"timestamp": TS_ISO, "avg_hashrate1h": 10.0, "avg_hashrate1d": 10.0}]
    query, args = pg.calls[0]
    assert f"FROM {table}" in query
    assert args == (ADDR, 7)


def test_pool_stats(fake_pg):
    pg = fake_pg([{"timestamp": TS, **HASHRATES}])

    body = call(get_pool_stats)

    assert body == [{"timestamp": TS_ISO, "avg_hashrate1h": 10.0, "avg_hashrate1d": 10.0}]
    assert pg.calls[0][1] == (ADDR,)


def test_total_pool_stats(fake_pg):
    fake_pg([{"day": TS, **HASHRATES}])

    body = call(get_total_pool_stats)

    assert body == [{"timestamp": TS_ISO, "avg_hashrate1h": 10.0, "avg_hashrate1d": 10.0}]


def test_workers_weights(fake_pg):
    pg = fake_pg([{"worker_id": "asic1", "avg_weight": Decimal("75.5"), "timestamp": TS}])

    body = call(get_workers_weights)

    assert body == [{"timestamp": TS_ISO, "worker_id": "asic1", "avg_weight": 75.5}]
    assert pg.calls[0][1] == (ADDR,)
