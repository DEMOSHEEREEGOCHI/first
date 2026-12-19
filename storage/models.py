from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True)
class Watch:
    origin: str
    destination: str
    depart_date: date
    return_date: date
    id: int | None = None
    created_at: datetime | None = None


@dataclass(frozen=True)
class PriceRecord:
    watch_id: int
    price: int
    checked_at: datetime
    id: int | None = None
