import unittest
from datetime import UTC, date, datetime

import aiosqlite

from services.aviasales import AviasalesError
from services.price_monitor import CheckResult, run_manual_check
from storage.db import connect, init_db, list_price_history, replace_watch
from storage.models import Watch


class FakeClient:
    def __init__(self, result: int | None = None, error: Exception | None = None) -> None:
        self.result = result
        self.error = error
        self.calls: list[tuple] = []

    async def fetch_min_price(
        self,
        origin: str,
        destination: str,
        depart_date: date,
        return_date: date,
    ) -> int | None:
        self.calls.append((origin, destination, depart_date, return_date))
        if self.error is not None:
            raise self.error
        return self.result


class PriceMonitorTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._connections: list[aiosqlite.Connection] = []

    async def asyncTearDown(self) -> None:
        for conn in self._connections:
            await conn.close()

    async def _setup_watch(self):
        conn = await connect(":memory:")
        self._connections.append(conn)
        await init_db(conn)
        watch = await replace_watch(
            conn, Watch("MOW", "LED", date(2026, 3, 10), date(2026, 3, 15))
        )
        return conn, watch

    async def test_run_manual_check_returns_price_and_saves_history(self) -> None:
        conn, watch = await self._setup_watch()
        client = FakeClient(result=45000)

        result = await run_manual_check(conn, client, watch)

        self.assertEqual(result, CheckResult(watch=watch, price=45000))
        history = await list_price_history(conn, watch.id)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0].price, 45000)
        self.assertEqual(history[0].watch_id, watch.id)

    async def test_run_manual_check_uses_injected_timestamp(self) -> None:
        conn, watch = await self._setup_watch()
        client = FakeClient(result=45000)
        fixed_now = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)

        result = await run_manual_check(conn, client, watch, now=fixed_now)

        self.assertEqual(result, CheckResult(watch=watch, price=45000))
        history = await list_price_history(conn, watch.id)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0].checked_at, fixed_now)

    async def test_run_manual_check_no_data_returns_none_and_saves_nothing(self) -> None:
        conn, watch = await self._setup_watch()
        client = FakeClient(result=None)

        result = await run_manual_check(conn, client, watch)

        self.assertEqual(result, CheckResult(watch=watch, price=None))
        self.assertEqual(
            client.calls,
            [("MOW", "LED", date(2026, 3, 10), date(2026, 3, 15))],
        )
        self.assertEqual(await list_price_history(conn, watch.id), [])

    async def test_run_manual_check_propagates_aviasales_error_without_history(
        self,
    ) -> None:
        conn, watch = await self._setup_watch()
        client = FakeClient(error=AviasalesError("rate limit"))

        with self.assertRaises(AviasalesError):
            await run_manual_check(conn, client, watch)

        self.assertEqual(client.calls, [("MOW", "LED", date(2026, 3, 10), date(2026, 3, 15))])
        self.assertEqual(await list_price_history(conn, watch.id), [])
