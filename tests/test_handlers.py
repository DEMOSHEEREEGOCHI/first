import re
import unittest
from datetime import date

import aiosqlite
from prometheus_client import REGISTRY

from bot.handlers import (
    RouteInputError,
    create_router,
    handle_check,
    handle_set_route,
    handle_start,
    parse_set_route_args,
)
from services.aviasales import AviasalesError
from storage.db import (
    connect,
    get_active_watch,
    init_db,
    list_price_history,
    replace_watch,
)
from storage.models import Watch


def metric_value(name: str, labels: dict[str, str] | None = None) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


class FakeMessage:
    def __init__(self, text: str = "") -> None:
        self.text: str | None = text
        self.answers: list[tuple[str, dict]] = []

    async def answer(self, text: str, **kwargs) -> None:
        self.answers.append((text, kwargs))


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


class ParseSetRouteArgsTestCase(unittest.TestCase):
    def test_parse_set_route_args_valid_normalizes_iata(self) -> None:
        watch = parse_set_route_args("/set_route mow led 2026-03-10 2026-03-15")

        self.assertEqual(
            watch,
            Watch("MOW", "LED", date(2026, 3, 10), date(2026, 3, 15)),
        )

    def test_parse_set_route_args_rejects_wrong_arg_count(self) -> None:
        invalid_texts = [
            "/set_route MOW LED 2026-03-10",
            "/set_route MOW LED 2026-03-10 2026-03-15 1",
        ]

        for text in invalid_texts:
            with self.assertRaises(RouteInputError, msg=text):
                parse_set_route_args(text)

    def test_parse_set_route_args_rejects_invalid_iata(self) -> None:
        with self.assertRaises(RouteInputError):
            parse_set_route_args("/set_route MO1 LED 2026-03-10 2026-03-15")

    def test_parse_set_route_args_rejects_invalid_date(self) -> None:
        with self.assertRaises(RouteInputError):
            parse_set_route_args("/set_route MOW LED 2026-13-40 2026-03-15")

    def test_parse_set_route_args_rejects_return_before_depart(self) -> None:
        with self.assertRaises(RouteInputError):
            parse_set_route_args("/set_route MOW LED 2026-03-15 2026-03-10")


class HandlersTestCase(unittest.IsolatedAsyncioTestCase):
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

    async def test_start_replies_with_commands_and_no_keyboard(self) -> None:
        message = FakeMessage("/start")
        before = metric_value("bot_commands_total", {"command": "start"})

        await handle_start(message)

        self.assertEqual(
            metric_value("bot_commands_total", {"command": "start"}) - before, 1
        )
        self.assertEqual(len(message.answers), 1)
        text, kwargs = message.answers[0]
        self.assertIn("/set_route", text)
        self.assertIn("/check", text)
        self.assertIsNone(kwargs.get("reply_markup"))

    async def test_set_route_saves_watch_and_confirms_in_russian(self) -> None:
        conn = await self._open_db()
        message = FakeMessage("/set_route mow led 2026-03-10 2026-03-15")
        before = metric_value("bot_commands_total", {"command": "set_route"})

        await handle_set_route(message, conn)

        self.assertEqual(
            metric_value("bot_commands_total", {"command": "set_route"}) - before, 1
        )
        self.assertEqual(len(message.answers), 1)
        text, _ = message.answers[0]
        self.assertRegex(text, re.compile("[а-яА-Я]"))
        self.assertIn("MOW", text)
        self.assertIn("LED", text)
        active = await get_active_watch(conn)
        self.assertIsNotNone(active)
        assert active is not None
        self.assertEqual(active.origin, "MOW")
        self.assertEqual(active.destination, "LED")
        self.assertEqual(active.depart_date, date(2026, 3, 10))
        self.assertEqual(active.return_date, date(2026, 3, 15))

    async def test_set_route_invalid_input_replies_error_and_does_not_save(
        self,
    ) -> None:
        conn = await self._open_db()
        message = FakeMessage("/set_route MOW LED 2026-03-10 2026-03-15 1")

        await handle_set_route(message, conn)

        self.assertEqual(len(message.answers), 1)
        text, _ = message.answers[0]
        self.assertRegex(text, re.compile("[а-яА-Я]"))
        self.assertIsNone(await get_active_watch(conn))

    async def test_check_without_watch_replies_and_does_not_call_api(self) -> None:
        conn = await self._open_db()
        client = FakeClient(result=42000)
        message = FakeMessage("/check")
        before_command = metric_value("bot_commands_total", {"command": "check"})
        before_no_watch = metric_value("bot_check_total", {"outcome": "no_watch"})
        before_duration = metric_value("bot_check_duration_seconds_count")

        await handle_check(message, conn, client)

        self.assertEqual(
            metric_value("bot_commands_total", {"command": "check"}) - before_command,
            1,
        )
        self.assertEqual(
            metric_value("bot_check_total", {"outcome": "no_watch"}) - before_no_watch,
            1,
        )
        self.assertEqual(
            metric_value("bot_check_duration_seconds_count") - before_duration, 1
        )
        self.assertGreater(metric_value("bot_last_check_timestamp_seconds"), 0.0)
        self.assertEqual(len(message.answers), 1)
        text, _ = message.answers[0]
        self.assertRegex(text, re.compile("[а-яА-Я]"))
        self.assertEqual(client.calls, [])

    async def test_check_with_watch_replies_price_and_saves_history(self) -> None:
        conn = await self._open_db()
        watch = await replace_watch(
            conn, Watch("MOW", "LED", date(2026, 3, 10), date(2026, 3, 15))
        )
        assert watch.id is not None
        watch_id = watch.id
        client = FakeClient(result=42000)
        message = FakeMessage("/check")
        before = metric_value("bot_check_total", {"outcome": "price"})

        await handle_check(message, conn, client)

        self.assertEqual(
            metric_value("bot_check_total", {"outcome": "price"}) - before, 1
        )
        self.assertEqual(len(message.answers), 1)
        text, _ = message.answers[0]
        self.assertIn("42000", text)
        self.assertIn("₽", text)
        self.assertEqual(
            client.calls,
            [("MOW", "LED", date(2026, 3, 10), date(2026, 3, 15))],
        )
        history = await list_price_history(conn, watch_id)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0].price, 42000)

    async def test_check_no_data_replies_no_data_and_saves_nothing(self) -> None:
        conn = await self._open_db()
        watch = await replace_watch(
            conn, Watch("MOW", "LED", date(2026, 3, 10), date(2026, 3, 15))
        )
        assert watch.id is not None
        watch_id = watch.id
        client = FakeClient(result=None)
        message = FakeMessage("/check")
        before = metric_value("bot_check_total", {"outcome": "no_data"})

        await handle_check(message, conn, client)

        self.assertEqual(
            metric_value("bot_check_total", {"outcome": "no_data"}) - before, 1
        )
        self.assertEqual(len(message.answers), 1)
        text, _ = message.answers[0]
        self.assertIn("нет данных", text.lower())
        self.assertEqual(await list_price_history(conn, watch_id), [])

    async def test_check_api_error_replies_error_and_saves_nothing(self) -> None:
        conn = await self._open_db()
        watch = await replace_watch(
            conn, Watch("MOW", "LED", date(2026, 3, 10), date(2026, 3, 15))
        )
        assert watch.id is not None
        watch_id = watch.id
        client = FakeClient(error=AviasalesError("rate limit"))
        message = FakeMessage("/check")
        before = metric_value("bot_check_total", {"outcome": "api_error"})

        await handle_check(message, conn, client)

        self.assertEqual(
            metric_value("bot_check_total", {"outcome": "api_error"}) - before, 1
        )
        self.assertEqual(len(message.answers), 1)
        text, _ = message.answers[0]
        self.assertRegex(text, re.compile("[а-яА-Я]"))
        self.assertEqual(await list_price_history(conn, watch_id), [])

    async def test_check_price_logs_outcome(self) -> None:
        conn = await self._open_db()
        await replace_watch(
            conn, Watch("MOW", "LED", date(2026, 3, 10), date(2026, 3, 15))
        )
        client = FakeClient(result=42000)
        message = FakeMessage("/check")

        with self.assertLogs("bot.handlers", level="INFO"):
            await handle_check(message, conn, client)

    async def test_check_api_error_logs_error(self) -> None:
        conn = await self._open_db()
        await replace_watch(
            conn, Watch("MOW", "LED", date(2026, 3, 10), date(2026, 3, 15))
        )
        client = FakeClient(error=AviasalesError("rate limit"))
        message = FakeMessage("/check")

        with self.assertLogs("bot.handlers", level="ERROR") as captured:
            await handle_check(message, conn, client)

        logs = "\n".join(captured.output)
        self.assertIn("outcome=api_error", logs)

    def test_only_start_set_route_check_commands_registered(self) -> None:
        router = create_router()

        callbacks = {handler.callback.__name__ for handler in router.message.handlers}

        self.assertEqual(
            callbacks, {"handle_start", "handle_set_route", "handle_check"}
        )
