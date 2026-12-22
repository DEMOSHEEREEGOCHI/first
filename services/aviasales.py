import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import date
from typing import Any, Protocol

import aiohttp

from config import (
    DEFAULT_AVIASALES_URL,
    DEFAULT_MAX_RETRIES,
    DEFAULT_REQUEST_TIMEOUT_SECONDS,
    DEFAULT_RETRY_BASE_DELAY_SECONDS,
)

logger = logging.getLogger(__name__)


class AviasalesError(Exception):
    pass


class HttpResponse(Protocol):
    status: int

    async def json(self) -> Any: ...


class HttpResponseContext(Protocol):
    async def __aenter__(self) -> HttpResponse: ...

    async def __aexit__(
        self, exc_type: object, exc: object, tb: object
    ) -> object: ...


class HttpSession(Protocol):
    def get(
        self,
        url: str,
        *,
        params: Mapping[str, str],
        headers: Mapping[str, str],
        timeout: aiohttp.ClientTimeout,
    ) -> HttpResponseContext: ...


def parse_min_price(payload: Mapping[str, Any]) -> int | None:
    if not payload.get("success"):
        error = payload.get("error") or "Aviasales API returned success=false"
        raise AviasalesError(str(error))

    data = payload.get("data")
    if not data or not isinstance(data, list):
        return None

    prices = [
        item["price"]
        for item in data
        if isinstance(item, Mapping) and isinstance(item.get("price"), (int, float))
    ]
    if not prices:
        return None

    return int(min(prices))


class AviasalesClient:
    def __init__(
        self,
        session: HttpSession | aiohttp.ClientSession,
        token: str,
        *,
        url: str = DEFAULT_AVIASALES_URL,
        timeout_seconds: float = DEFAULT_REQUEST_TIMEOUT_SECONDS,
        max_retries: int = DEFAULT_MAX_RETRIES,
        base_delay_seconds: float = DEFAULT_RETRY_BASE_DELAY_SECONDS,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._session = session
        self._token = token
        self._url = url
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._base_delay_seconds = base_delay_seconds
        self._sleep = sleep

    async def fetch_min_price(
        self,
        origin: str,
        destination: str,
        depart_date: date,
        return_date: date,
    ) -> int | None:
        params = {
            "origin": origin,
            "destination": destination,
            "departure_at": depart_date.isoformat(),
            "return_at": return_date.isoformat(),
            "one_way": "false",
            "currency": "rub",
            "sorting": "price",
            "direct": "false",
        }
        headers = {"X-Access-Token": self._token}
        timeout = aiohttp.ClientTimeout(total=self._timeout_seconds)

        for attempt in range(self._max_retries + 1):
            try:
                async with self._session.get(
                    self._url,
                    params=params,
                    headers=headers,
                    timeout=timeout,
                ) as response:
                    if response.status == 429:
                        if attempt < self._max_retries:
                            await self._sleep(
                                self._base_delay_seconds * (2**attempt)
                            )
                            continue
                        raise AviasalesError("Aviasales API rate limit exceeded")

                    if response.status >= 400:
                        logger.error(
                            "Aviasales API request failed with status %s",
                            response.status,
                        )
                        raise AviasalesError(
                            f"Aviasales API request failed with status {response.status}"
                        )

                    payload = await response.json()
                    return parse_min_price(payload)
            except (TimeoutError, aiohttp.ClientError) as exc:
                if attempt < self._max_retries:
                    logger.warning(
                        "Aviasales API request failed (%s), retrying attempt %s",
                        exc,
                        attempt + 1,
                    )
                    await self._sleep(self._base_delay_seconds * (2**attempt))
                    continue
                raise AviasalesError(
                    f"Aviasales API request failed after retries: {exc}"
                ) from exc

        raise AviasalesError("Aviasales API request failed after retries")
