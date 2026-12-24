import time

from aiohttp import web
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

from config import DEFAULT_METRICS_PORT

COMMANDS_TOTAL = Counter(
    "bot_commands_total",
    "Total number of handled bot commands",
    ["command"],
)
CHECK_TOTAL = Counter(
    "bot_check_total",
    "Total number of /check outcomes",
    ["outcome"],
)
CHECK_DURATION = Histogram(
    "bot_check_duration_seconds",
    "Duration of /check handling in seconds",
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0),
)
LAST_CHECK_TIMESTAMP = Gauge(
    "bot_last_check_timestamp_seconds",
    "Unix timestamp of the last /check",
)
AVIASALES_REQUESTS = Counter(
    "aviasales_requests_total",
    "Total number of Aviasales API request results (ok, no_data, error)",
    ["result"],
)
AVIASALES_RETRIES = Counter(
    "aviasales_retries_total",
    "Total number of Aviasales API retries",
)
AVIASALES_DURATION = Histogram(
    "aviasales_request_duration_seconds",
    "Duration of Aviasales API requests in seconds",
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)


def inc_command(command: str) -> None:
    COMMANDS_TOTAL.labels(command=command).inc()


def observe_check(outcome: str, duration: float) -> None:
    CHECK_TOTAL.labels(outcome=outcome).inc()
    CHECK_DURATION.observe(duration)


def set_last_check_timestamp(timestamp: float | None = None) -> None:
    LAST_CHECK_TIMESTAMP.set(time.time() if timestamp is None else timestamp)


def record_aviasales_request(result: str, duration: float) -> None:
    AVIASALES_REQUESTS.labels(result=result).inc()
    AVIASALES_DURATION.observe(duration)


def inc_aviasales_retry() -> None:
    AVIASALES_RETRIES.inc()


async def handle_metrics(request: web.Request) -> web.Response:
    return web.Response(
        body=generate_latest(),
        headers={"Content-Type": CONTENT_TYPE_LATEST},
    )


async def handle_healthz(request: web.Request) -> web.Response:
    return web.Response(text="ok")


def create_metrics_app() -> web.Application:
    app = web.Application()
    app.router.add_get("/metrics", handle_metrics)
    app.router.add_get("/healthz", handle_healthz)
    return app


async def start_metrics_server(
    host: str = "0.0.0.0",
    port: int = DEFAULT_METRICS_PORT,
) -> web.AppRunner:
    runner = web.AppRunner(create_metrics_app())
    await runner.setup()
    site = web.TCPSite(runner, host=host, port=port)
    try:
        await site.start()
    except Exception:
        await runner.cleanup()
        raise
    return runner


async def stop_metrics_server(runner: web.AppRunner) -> None:
    await runner.cleanup()
