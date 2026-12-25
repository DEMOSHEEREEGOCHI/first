import logging
import re
import time
from datetime import date
from typing import Any, Protocol

import aiosqlite
from aiogram import Router
from aiogram.filters import Command

from bot.notifications import format_no_data_reply, format_price_reply
from services.aviasales import AviasalesError
from services.metrics import (
    inc_command,
    observe_check,
    set_last_check_timestamp,
)
from services.price_monitor import PriceFetcher, run_manual_check
from storage.db import get_active_watch, replace_watch
from storage.models import Watch

logger = logging.getLogger(__name__)

IATA_RE = re.compile(r"^[A-Za-z]{3}$")


class MessageLike(Protocol):
    text: str | None

    async def answer(self, text: str) -> Any: ...


class RouteInputError(ValueError):
    pass


def parse_set_route_args(text: str) -> Watch:
    parts = text.split()
    if parts and parts[0].startswith("/"):
        parts = parts[1:]

    if len(parts) != 4:
        raise RouteInputError(
            "Ожидается формат: /set_route MOW LED 2026-03-10 2026-03-15"
        )

    origin, destination, depart_raw, return_raw = parts
    if not IATA_RE.match(origin) or not IATA_RE.match(destination):
        raise RouteInputError("IATA-коды должны состоять из 3 латинских букв")

    try:
        depart_date = date.fromisoformat(depart_raw)
        return_date = date.fromisoformat(return_raw)
    except ValueError as exc:
        raise RouteInputError(
            "Даты должны быть в формате YYYY-MM-DD"
        ) from exc

    if return_date < depart_date:
        raise RouteInputError("Дата возвращения не может быть раньше даты вылета")

    return Watch(
        origin=origin.upper(),
        destination=destination.upper(),
        depart_date=depart_date,
        return_date=return_date,
    )


def create_router() -> Router:
    router = Router()
    router.message.register(handle_start, Command("start"))
    router.message.register(handle_set_route, Command("set_route"))
    router.message.register(handle_check, Command("check"))
    return router


async def handle_start(message: MessageLike) -> None:
    inc_command("start")
    logger.info("Command /start received")
    await message.answer(
        "Привет! Доступные команды:\n"
        "/set_route MOW LED 2026-03-10 2026-03-15 — задать маршрут\n"
        "/check — проверить текущую цену"
    )


async def handle_set_route(
    message: MessageLike,
    conn: aiosqlite.Connection,
) -> None:
    inc_command("set_route")
    logger.info("Command /set_route received")
    try:
        watch = parse_set_route_args(message.text or "")
    except RouteInputError as exc:
        logger.warning("Invalid /set_route input: %s", exc)
        await message.answer(f"Не удалось сохранить маршрут: {exc}")
        return

    saved = await replace_watch(conn, watch)
    logger.info(
        "Watch saved: %s -> %s (%s..%s)",
        saved.origin,
        saved.destination,
        saved.depart_date.isoformat(),
        saved.return_date.isoformat(),
    )
    await message.answer(
        f"Маршрут сохранён: {saved.origin} → {saved.destination}\n"
        f"Даты: {saved.depart_date.isoformat()} — {saved.return_date.isoformat()}"
    )


async def handle_check(
    message: MessageLike,
    conn: aiosqlite.Connection,
    client: PriceFetcher,
) -> None:
    inc_command("check")
    logger.info("Command /check received")
    started = time.perf_counter()
    watch = await get_active_watch(conn)
    if watch is None:
        observe_check("no_watch", time.perf_counter() - started)
        set_last_check_timestamp()
        logger.info("Check result: no active watch")
        await message.answer(
            "Сначала задайте маршрут командой /set_route MOW LED 2026-03-10 2026-03-15"
        )
        return

    try:
        result = await run_manual_check(conn, client, watch)
    except AviasalesError:
        observe_check("api_error", time.perf_counter() - started)
        set_last_check_timestamp()
        logger.exception(
            "Check result for %s -> %s: outcome=api_error",
            watch.origin,
            watch.destination,
        )
        await message.answer("Не удалось получить цену. Попробуйте позже.")
        return

    outcome = "no_data" if result.price is None else "price"
    observe_check(outcome, time.perf_counter() - started)
    set_last_check_timestamp()

    if result.price is None:
        logger.info(
            "Check result for %s -> %s: outcome=no_data",
            watch.origin,
            watch.destination,
        )
        await message.answer(format_no_data_reply(watch))
    else:
        logger.info(
            "Check result for %s -> %s: outcome=price price=%s RUB",
            watch.origin,
            watch.destination,
            result.price,
        )
        await message.answer(format_price_reply(watch, result.price))
