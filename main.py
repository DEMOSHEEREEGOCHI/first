import asyncio
import logging

import aiohttp
import aiosqlite
from aiogram import Bot, Dispatcher

from bot.handlers import create_router
from config import DEFAULT_METRICS_PORT, load_settings
from services.aviasales import AviasalesClient
from services.metrics import start_metrics_server, stop_metrics_server
from storage.db import connect, init_db


def create_dispatcher(
    conn: aiosqlite.Connection,
    client: AviasalesClient,
) -> Dispatcher:
    dispatcher = Dispatcher()
    dispatcher.include_router(create_router())
    dispatcher["conn"] = conn
    dispatcher["client"] = client
    return dispatcher


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings = load_settings()
    conn = await connect(settings.db_path)
    session = aiohttp.ClientSession()
    metrics_runner = None
    try:
        await init_db(conn)
        metrics_runner = await start_metrics_server(port=DEFAULT_METRICS_PORT)
        client = AviasalesClient(
            session,
            settings.aviasales_api_token,
            timeout_seconds=settings.request_timeout_seconds,
            max_retries=settings.max_retries,
            base_delay_seconds=settings.retry_base_delay_seconds,
        )
        bot = Bot(token=settings.telegram_bot_token)
        dispatcher = create_dispatcher(conn, client)
        await dispatcher.start_polling(bot)
    finally:
        if metrics_runner is not None:
            await stop_metrics_server(metrics_runner)
        await session.close()
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
