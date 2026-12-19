from storage.models import Watch


def format_price_reply(watch: Watch, price: int) -> str:
    return (
        f"Цена по маршруту {watch.origin} → {watch.destination}\n"
        f"Даты: {watch.depart_date.isoformat()} — {watch.return_date.isoformat()}\n"
        f"Текущая цена: {price} ₽"
    )


def format_no_data_reply(watch: Watch) -> str:
    return (
        f"Нет данных по маршруту {watch.origin} → {watch.destination}\n"
        f"Даты: {watch.depart_date.isoformat()} — {watch.return_date.isoformat()}"
    )
