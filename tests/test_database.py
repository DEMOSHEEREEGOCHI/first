import unittest
from datetime import UTC, date, datetime

import aiosqlite

from storage.db import (
    add_price_record,
    connect,
    get_active_watch,
    init_db,
    list_price_history,
    replace_watch,
)
from storage.models import Watch


class DatabaseTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._connections: list[aiosqlite.Connection] = []

    async def asyncTearDown(self) -> None:
        for conn in self._connections:
            await conn.close()

    async def _open_db(self):
        conn = await connect(":memory:")
        self._connections.append(conn)
        await init_db(conn)
        return conn


class TestInitDb(DatabaseTestCase):
    async def test_init_db_creates_tables(self) -> None:
        conn = await self._open_db()

        async with conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ) as cursor:
            rows = await cursor.fetchall()

        tables = {row[0] for row in rows}
        self.assertTrue(
            {"watches", "price_history"}.issubset(tables),
            msg=f"Expected watches and price_history tables, got {tables}",
        )


class TestWatches(DatabaseTestCase):
    async def test_replace_watch_returns_watch_with_id(self) -> None:
        conn = await self._open_db()
        watch = Watch("MOW", "LED", date(2026, 3, 10), date(2026, 3, 15))

        saved = await replace_watch(conn, watch)

        self.assertIsNotNone(saved)
        self.assertIsNotNone(saved.id, msg="replace_watch must assign an id")
        self.assertIsNotNone(
            saved.created_at, msg="replace_watch must set created_at"
        )
        self.assertEqual(saved.origin, "MOW")
        self.assertEqual(saved.destination, "LED")
        self.assertEqual(saved.depart_date, date(2026, 3, 10))
        self.assertEqual(saved.return_date, date(2026, 3, 15))

    async def test_get_active_watch_roundtrip(self) -> None:
        conn = await self._open_db()
        saved = await replace_watch(
            conn, Watch("MOW", "LED", date(2026, 3, 10), date(2026, 3, 15))
        )

        active = await get_active_watch(conn)

        self.assertIsNotNone(active, msg="active watch must be stored and read back")
        assert active is not None
        self.assertEqual(active.id, saved.id)
        self.assertEqual(active.origin, saved.origin)
        self.assertEqual(active.destination, saved.destination)
        self.assertEqual(active.depart_date, saved.depart_date)
        self.assertEqual(active.return_date, saved.return_date)
        self.assertEqual(active.created_at, saved.created_at)

    async def test_replace_watch_replaces_previous_watch(self) -> None:
        conn = await self._open_db()
        first = await replace_watch(
            conn, Watch("MOW", "LED", date(2026, 3, 10), date(2026, 3, 15))
        )
        second = await replace_watch(
            conn, Watch("MOW", "AER", date(2026, 5, 1), date(2026, 5, 5))
        )

        active = await get_active_watch(conn)

        self.assertNotEqual(second.id, first.id)
        self.assertIsNotNone(active)
        assert active is not None
        self.assertEqual(active.id, second.id)
        self.assertEqual(active.destination, "AER")
        async with conn.execute("SELECT COUNT(*) FROM watches") as cursor:
            count = (await cursor.fetchone())[0]
        self.assertEqual(count, 1)


class TestPriceHistory(DatabaseTestCase):
    async def test_add_price_record_and_list_history_in_order(self) -> None:
        conn = await self._open_db()
        watch = await replace_watch(
            conn, Watch("MOW", "LED", date(2026, 3, 10), date(2026, 3, 15))
        )
        self.assertIsNotNone(watch.id)
        assert watch.id is not None
        watch_id = watch.id
        first_time = datetime(2026, 3, 1, 10, 0, tzinfo=UTC)
        second_time = datetime(2026, 3, 1, 10, 30, tzinfo=UTC)

        first = await add_price_record(conn, watch_id, 45000, first_time)
        second = await add_price_record(conn, watch_id, 42000, second_time)
        history = await list_price_history(conn, watch_id)

        self.assertIsNotNone(first, msg="add_price_record must return a record")
        self.assertIsNotNone(second, msg="add_price_record must return a record")
        self.assertIsNotNone(first.id)
        self.assertIsNotNone(second.id)
        self.assertEqual([record.id for record in history], [first.id, second.id])
        self.assertEqual([record.price for record in history], [45000, 42000])
        self.assertEqual(
            [record.checked_at for record in history], [first_time, second_time]
        )
        self.assertTrue(all(record.watch_id == watch_id for record in history))

    async def test_replace_watch_cascades_old_history(self) -> None:
        conn = await self._open_db()
        first = await replace_watch(
            conn, Watch("MOW", "LED", date(2026, 3, 10), date(2026, 3, 15))
        )
        self.assertIsNotNone(first.id)
        assert first.id is not None
        await add_price_record(
            conn, first.id, 45000, datetime(2026, 3, 1, 10, 0, tzinfo=UTC)
        )

        await replace_watch(
            conn, Watch("MOW", "AER", date(2026, 5, 1), date(2026, 5, 5))
        )

        async with conn.execute("SELECT COUNT(*) FROM price_history") as cursor:
            count = (await cursor.fetchone())[0]
        self.assertEqual(count, 0, msg="old watch history must be deleted by cascade")

    async def test_list_price_history_for_old_watch_returns_empty(self) -> None:
        conn = await self._open_db()
        first = await replace_watch(
            conn, Watch("MOW", "LED", date(2026, 3, 10), date(2026, 3, 15))
        )
        self.assertIsNotNone(first.id)
        assert first.id is not None
        first_id = first.id
        record = await add_price_record(
            conn, first_id, 45000, datetime(2026, 3, 1, 10, 0, tzinfo=UTC)
        )
        self.assertIsNotNone(record, msg="record must be saved before replacement")
        await replace_watch(
            conn, Watch("MOW", "AER", date(2026, 5, 1), date(2026, 5, 5))
        )

        history = await list_price_history(conn, first_id)

        self.assertEqual(history, [])
