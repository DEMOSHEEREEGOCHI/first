from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Protocol

import aiosqlite

from storage.db import add_price_record
from storage.models import Watch


class PriceFetcher(Protocol):
    async def fetch_min_price(
        self,
        origin: str,
        destination: str,
        depart_date: date,
        return_date: date,
    ) -> int | None: ...


@dataclass(frozen=True)
class CheckResult:
    watch: Watch
    price: int | None


async def run_manual_check(
    conn: aiosqlite.Connection,
    client: PriceFetcher,
    watch: Watch,
    *,
    now: datetime | None = None,
) -> CheckResult:
    price = await client.fetch_min_price(
        watch.origin,
        watch.destination,
        watch.depart_date,
        watch.return_date,
    )

    if price is not None:
        assert watch.id is not None
        checked_at = now or datetime.now(UTC)
        await add_price_record(conn, watch.id, price, checked_at)

    return CheckResult(watch=watch, price=price)
