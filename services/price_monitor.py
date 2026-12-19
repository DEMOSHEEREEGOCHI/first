from dataclasses import dataclass
from datetime import datetime, timezone

import aiosqlite

from services.aviasales import AviasalesClient
from storage.db import add_price_record
from storage.models import Watch


@dataclass(frozen=True)
class CheckResult:
    watch: Watch
    price: int | None


async def run_manual_check(
    conn: aiosqlite.Connection,
    client: AviasalesClient,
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
        checked_at = now or datetime.now(timezone.utc)
        await add_price_record(conn, watch.id, price, checked_at)

    return CheckResult(watch=watch, price=price)
