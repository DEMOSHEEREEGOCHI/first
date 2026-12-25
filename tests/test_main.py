import logging
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import aiosqlite
from aiogram import Dispatcher

from config import Settings
from main import create_dispatcher, main
from services.aviasales import AviasalesClient


def make_settings() -> Settings:
    return Settings(
        telegram_bot_token="tg-token",
        aviasales_api_token="av-token",
        db_path="test.db",
    )


class CreateDispatcherTestCase(unittest.TestCase):
    def test_create_dispatcher_passes_dependencies(self) -> None:
        conn = MagicMock(spec=aiosqlite.Connection)
        client = MagicMock(spec=AviasalesClient)

        dispatcher = create_dispatcher(conn, client)

        self.assertIsInstance(dispatcher, Dispatcher)
        self.assertIs(dispatcher["conn"], conn)
        self.assertIs(dispatcher["client"], client)
        self.assertEqual(len(dispatcher.sub_routers), 1)


class MainTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_main_registers_router_and_starts_polling(self) -> None:
        settings = make_settings()
        conn = MagicMock()
        conn.close = AsyncMock()
        session = MagicMock()
        session.close = AsyncMock()
        bot = MagicMock()
        client = MagicMock()
        dispatcher = MagicMock()
        dispatcher.start_polling = AsyncMock()
        metrics_runner = MagicMock()

        with (
            patch("main.load_settings", return_value=settings) as load_settings,
            patch("main.connect", AsyncMock(return_value=conn)) as connect,
            patch("main.init_db", AsyncMock()) as init_db,
            patch("main.aiohttp.ClientSession", return_value=session) as session_cls,
            patch("main.AviasalesClient", return_value=client) as client_cls,
            patch("main.Bot", return_value=bot) as bot_cls,
            patch("main.create_dispatcher", return_value=dispatcher) as create_dp,
            patch(
                "main.start_metrics_server", AsyncMock(return_value=metrics_runner)
            ) as start_metrics,
            patch("main.stop_metrics_server", AsyncMock()) as stop_metrics,
        ):
            await main()

        load_settings.assert_called_once_with()
        connect.assert_awaited_once_with("test.db")
        init_db.assert_awaited_once_with(conn)
        session_cls.assert_called_once_with()
        client_cls.assert_called_once_with(
            session,
            "av-token",
            timeout_seconds=10.0,
            max_retries=3,
            base_delay_seconds=1.0,
        )
        bot_cls.assert_called_once_with(token="tg-token")
        create_dp.assert_called_once_with(conn, client)
        start_metrics.assert_awaited_once_with(port=9101)
        dispatcher.start_polling.assert_awaited_once_with(bot)
        stop_metrics.assert_awaited_once_with(metrics_runner)
        session.close.assert_awaited_once_with()
        conn.close.assert_awaited_once_with()

    async def test_configure_logging_sets_info_level(self) -> None:
        settings = make_settings()
        conn = MagicMock()
        conn.close = AsyncMock()
        session = MagicMock()
        session.close = AsyncMock()
        dispatcher = MagicMock()
        dispatcher.start_polling = AsyncMock()

        with (
            patch("main.logging.basicConfig") as basic_config,
            patch("main.load_settings", return_value=settings),
            patch("main.connect", AsyncMock(return_value=conn)),
            patch("main.init_db", AsyncMock()),
            patch("main.aiohttp.ClientSession", return_value=session),
            patch("main.AviasalesClient", return_value=MagicMock()),
            patch("main.Bot", return_value=MagicMock()),
            patch("main.create_dispatcher", return_value=dispatcher),
            patch("main.start_metrics_server", AsyncMock(return_value=MagicMock())),
            patch("main.stop_metrics_server", AsyncMock()),
        ):
            await main()

        basic_config.assert_called_once()
        kwargs = basic_config.call_args.kwargs
        self.assertEqual(kwargs.get("level"), logging.INFO)
        log_format = kwargs.get("format", "")
        self.assertIn("%(levelname)s", log_format)
        self.assertIn("%(message)s", log_format)

    async def test_main_closes_session_and_db_on_shutdown(self) -> None:
        settings = make_settings()
        conn = MagicMock()
        conn.close = AsyncMock()
        session = MagicMock()
        session.close = AsyncMock()
        dispatcher = MagicMock()
        dispatcher.start_polling = AsyncMock(side_effect=RuntimeError("polling failed"))
        metrics_runner = MagicMock()

        with (
            patch("main.load_settings", return_value=settings),
            patch("main.connect", AsyncMock(return_value=conn)),
            patch("main.init_db", AsyncMock()),
            patch("main.aiohttp.ClientSession", return_value=session),
            patch("main.AviasalesClient", return_value=MagicMock()),
            patch("main.Bot", return_value=MagicMock()),
            patch("main.create_dispatcher", return_value=dispatcher),
            patch(
                "main.start_metrics_server", AsyncMock(return_value=metrics_runner)
            ) as start_metrics,
            patch("main.stop_metrics_server", AsyncMock()) as stop_metrics,
            self.assertRaises(RuntimeError),
        ):
            await main()

        start_metrics.assert_awaited_once_with(port=9101)
        stop_metrics.assert_awaited_once_with(metrics_runner)
        session.close.assert_awaited_once_with()
        conn.close.assert_awaited_once_with()
