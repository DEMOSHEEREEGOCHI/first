from datetime import date, datetime, timezone

import aiosqlite

from storage.models import PriceRecord, Watch


async def connect(db_path: str) -> aiosqlite.Connection:
    conn = await aiosqlite.connect(db_path)
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA foreign_keys = ON")
    return conn


async def init_db(conn: aiosqlite.Connection) -> None:
    await conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS watches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            origin TEXT NOT NULL,
            destination TEXT NOT NULL,
            depart_date TEXT NOT NULL,
            return_date TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS price_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            watch_id INTEGER NOT NULL REFERENCES watches(id) ON DELETE CASCADE,
            price INTEGER NOT NULL,
            checked_at TEXT NOT NULL
        );
        """
    )
    await conn.commit()


async def replace_watch(conn: aiosqlite.Connection, watch: Watch) -> Watch:
    created_at = datetime.now(timezone.utc)

    await conn.execute("DELETE FROM watches")
    cursor = await conn.execute(
        """
        INSERT INTO watches (origin, destination, depart_date, return_date, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            watch.origin,
            watch.destination,
            watch.depart_date.isoformat(),
            watch.return_date.isoformat(),
            created_at.isoformat(),
        ),
    )
    await conn.commit()

    return Watch(
        origin=watch.origin,
        destination=watch.destination,
        depart_date=watch.depart_date,
        return_date=watch.return_date,
        id=cursor.lastrowid,
        created_at=created_at,
    )


async def get_active_watch(conn: aiosqlite.Connection) -> Watch | None:
    async with conn.execute(
        """
        SELECT id, origin, destination, depart_date, return_date, created_at
        FROM watches
        ORDER BY id DESC
        LIMIT 1
        """
    ) as cursor:
        row = await cursor.fetchone()

    if row is None:
        return None

    return Watch(
        id=row["id"],
        origin=row["origin"],
        destination=row["destination"],
        depart_date=date.fromisoformat(row["depart_date"]),
        return_date=date.fromisoformat(row["return_date"]),
        created_at=datetime.fromisoformat(row["created_at"]),
    )


async def add_price_record(
    conn: aiosqlite.Connection,
    watch_id: int,
    price: int,
    checked_at: datetime,
) -> PriceRecord:
    cursor = await conn.execute(
        """
        INSERT INTO price_history (watch_id, price, checked_at)
        VALUES (?, ?, ?)
        """,
        (watch_id, price, checked_at.isoformat()),
    )
    await conn.commit()

    return PriceRecord(
        watch_id=watch_id,
        price=price,
        checked_at=checked_at,
        id=cursor.lastrowid,
    )


async def list_price_history(
    conn: aiosqlite.Connection,
    watch_id: int,
) -> list[PriceRecord]:
    async with conn.execute(
        """
        SELECT id, watch_id, price, checked_at
        FROM price_history
        WHERE watch_id = ?
        ORDER BY id ASC
        """,
        (watch_id,),
    ) as cursor:
        rows = await cursor.fetchall()

    return [
        PriceRecord(
            id=row["id"],
            watch_id=row["watch_id"],
            price=row["price"],
            checked_at=datetime.fromisoformat(row["checked_at"]),
        )
        for row in rows
    ]
