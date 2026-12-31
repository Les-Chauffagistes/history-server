import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.apis.chauffagistes_pool.utils import upload
from src.database import postgre
from src.settings import settings


class FakeConnection:
    def __init__(self, error: Exception | None = None):
        self.copy_records_to_table = AsyncMock(side_effect=error)

    @asynccontextmanager
    async def transaction(self):
        yield


class FakePool:
    def __init__(self, connection):
        self.connection = connection

    @asynccontextmanager
    async def acquire(self):
        yield self.connection


def worker(name: str):
    return SimpleNamespace(
        workername=name, hashrate1m="1K", hashrate5m="2K", hashrate1hr="3K", hashrate1d="4K", hashrate7d="5K"
    )


@pytest.fixture
def connect(monkeypatch):
    def install(error: Exception | None = None):
        connection = FakeConnection(error)
        monkeypatch.setattr(upload, "app", {"db_pool": FakePool(connection)})
        return connection

    return install


def test_archive_stats_stores_weight_as_percentage(connect):
    connection = connect()
    user = SimpleNamespace(worker=[worker("addr.asic1"), worker("addr")])

    asyncio.run(upload.archive_stats("addr", user, {"addr.asic1": SimpleNamespace(percentage=0.25)}))

    records = connection.copy_records_to_table.await_args.kwargs["records"]
    assert records == [
        ("asic1", 1000, 2000, 3000, 4000, 5000, 25.0, "addr"),
        ("worker sans nom", 1000, 2000, 3000, 4000, 5000, 0.0, "addr"),
    ]


def test_archive_stats_without_worker_writes_nothing(connect):
    connection = connect()

    asyncio.run(upload.archive_stats("addr", SimpleNamespace(worker=[]), {}))

    connection.copy_records_to_table.assert_not_awaited()


def test_archive_stats_propagates_database_errors(connect):
    connect(RuntimeError("db down"))

    with pytest.raises(RuntimeError, match="db down"):
        asyncio.run(upload.archive_stats("addr", SimpleNamespace(worker=[worker("addr.asic1")]), {}))


def test_db_pool_lifecycle_uses_database_url(monkeypatch):
    pool = AsyncMock()
    create_pool = AsyncMock(return_value=pool)
    monkeypatch.setattr(postgre, "create_pool", create_pool)
    monkeypatch.setattr(postgre, "POOL", postgre.PoolProvider(None))
    app = {}

    asyncio.run(postgre.create_db_pool(app))

    assert create_pool.await_args.args == (settings.database_url,)
    assert app["db_pool"] is pool
    assert postgre.POOL.get() is pool

    asyncio.run(postgre.close_db_pool(app))
    pool.close.assert_awaited_once()


def test_setup_connection_registers_json_codec():
    connection = AsyncMock()

    asyncio.run(postgre.setup_connection(connection))

    assert connection.set_type_codec.await_args.args == ("json",)


def test_pool_provider_fails_before_initialization():
    with pytest.raises(RuntimeError, match="Pool not initialized"):
        postgre.PoolProvider(None).get()
