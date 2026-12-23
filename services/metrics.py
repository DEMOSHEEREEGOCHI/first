from aiohttp import web


def inc_command(command: str) -> None:
    return None


def observe_check(outcome: str, duration: float) -> None:
    return None


def set_last_check_timestamp(timestamp: float | None = None) -> None:
    return None


def record_aviasales_request(result: str, duration: float) -> None:
    return None


def inc_aviasales_retry() -> None:
    return None


def create_metrics_app() -> web.Application:
    return web.Application()
