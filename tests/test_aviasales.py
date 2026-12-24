import inspect
import unittest
from collections.abc import Mapping
from datetime import date
from unittest.mock import AsyncMock

import aiohttp
from prometheus_client import REGISTRY

from config import (
    DEFAULT_AVIASALES_URL,
    DEFAULT_MAX_RETRIES,
    DEFAULT_REQUEST_TIMEOUT_SECONDS,
    DEFAULT_RETRY_BASE_DELAY_SECONDS,
)
from services.aviasales import AviasalesClient, AviasalesError, parse_min_price


def metric_value(name: str, labels: dict[str, str] | None = None) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


def success_payload(price: int) -> dict:
    return {
        "success": True,
        "data": [{"price": price}],
        "error": None,
        "currency": "rub",
    }


class FakeResponse:
    def __init__(self, status: int = 200, payload: dict | None = None) -> None:
        self.status = status
        self._payload = payload

    async def json(self) -> dict | None:
        return self._payload


class FakeGetContext:
    def __init__(self, item: FakeResponse | BaseException) -> None:
        self._item = item

    async def __aenter__(self) -> FakeResponse:
        if isinstance(self._item, BaseException):
            raise self._item
        return self._item

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> bool:
        return False


class FakeSession:
    def __init__(self, items: list[FakeResponse | BaseException]) -> None:
        self._items = list(items)
        self.calls: list[dict] = []

    def get(
        self,
        url: str,
        *,
        params: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
        timeout: aiohttp.ClientTimeout | None = None,
    ) -> FakeGetContext:
        self.calls.append(
            {"url": url, "params": params, "headers": headers, "timeout": timeout}
        )
        if not self._items:
            raise AssertionError("unexpected extra HTTP request")
        return FakeGetContext(self._items.pop(0))


class ParseMinPriceTestCase(unittest.TestCase):
    def test_parse_min_price_returns_minimum_from_data(self) -> None:
        payload = {
            "success": True,
            "data": [{"price": 45000}, {"price": 42000}, {"price": 47000}],
            "error": None,
        }

        self.assertEqual(parse_min_price(payload), 42000)

    def test_parse_min_price_returns_none_for_empty_data(self) -> None:
        payload = {"success": True, "data": [], "error": None}

        self.assertIsNone(parse_min_price(payload))

    def test_parse_min_price_returns_none_for_missing_data(self) -> None:
        payload = {"success": True, "error": None}

        self.assertIsNone(parse_min_price(payload))

    def test_parse_min_price_returns_none_for_empty_mapping(self) -> None:
        payload = {"success": True, "data": {}, "error": None}

        self.assertIsNone(parse_min_price(payload))

    def test_parse_min_price_raises_on_success_false(self) -> None:
        payload = {"success": False, "data": {}, "error": "bad token"}

        with self.assertRaises(AviasalesError):
            parse_min_price(payload)


class AviasalesClientTestCase(unittest.IsolatedAsyncioTestCase):
    def _make_client(self, session: FakeSession, **kwargs) -> AviasalesClient:
        token = kwargs.pop("token", "secret-token")
        return AviasalesClient(session, token, **kwargs)

    async def test_fetch_min_price_success(self) -> None:
        session = FakeSession([FakeResponse(200, success_payload(42000))])
        client = self._make_client(session)

        result = await client.fetch_min_price(
            "MOW", "LED", date(2026, 3, 10), date(2026, 3, 15)
        )

        self.assertEqual(result, 42000)

    async def test_fetch_min_price_sends_token_header_and_rub_currency(self) -> None:
        session = FakeSession([FakeResponse(200, success_payload(42000))])
        client = self._make_client(session)

        await client.fetch_min_price(
            "MOW", "LED", date(2026, 3, 10), date(2026, 3, 15)
        )

        self.assertEqual(len(session.calls), 1)
        call = session.calls[0]
        self.assertEqual(
            call["url"],
            "https://api.travelpayouts.com/aviasales/v3/prices_for_dates",
        )
        self.assertEqual(call["headers"]["X-Access-Token"], "secret-token")
        self.assertEqual(call["params"]["origin"], "MOW")
        self.assertEqual(call["params"]["destination"], "LED")
        self.assertEqual(call["params"]["departure_at"], "2026-03-10")
        self.assertEqual(call["params"]["return_at"], "2026-03-15")
        self.assertEqual(call["params"]["currency"], "rub")
        self.assertEqual(call["params"]["one_way"], "false")
        self.assertEqual(call["params"]["sorting"], "price")
        self.assertEqual(call["params"]["direct"], "false")

    async def test_fetch_min_price_does_not_put_token_in_url(self) -> None:
        session = FakeSession([FakeResponse(200, success_payload(42000))])
        client = self._make_client(session)

        await client.fetch_min_price(
            "MOW", "LED", date(2026, 3, 10), date(2026, 3, 15)
        )

        self.assertEqual(len(session.calls), 1)
        call = session.calls[0]
        self.assertNotIn("secret-token", call["url"])
        self.assertNotIn("secret-token", str(call["params"]))

    async def test_fetch_min_price_returns_none_when_no_data(self) -> None:
        payload = {"success": True, "data": [], "error": None}
        session = FakeSession([FakeResponse(200, payload)])
        client = self._make_client(session)

        result = await client.fetch_min_price(
            "MOW", "LED", date(2026, 3, 10), date(2026, 3, 15)
        )

        self.assertEqual(len(session.calls), 1)
        self.assertIsNone(result)

    async def test_fetch_min_price_retries_429_then_succeeds(self) -> None:
        sleep = AsyncMock()
        session = FakeSession(
            [FakeResponse(429), FakeResponse(200, success_payload(42000))]
        )
        client = self._make_client(session, sleep=sleep)

        result = await client.fetch_min_price(
            "MOW", "LED", date(2026, 3, 10), date(2026, 3, 15)
        )

        self.assertEqual(result, 42000)
        self.assertEqual(len(session.calls), 2)
        self.assertEqual(sleep.await_count, 1)

    async def test_fetch_min_price_gives_up_after_max_retries_on_429(self) -> None:
        sleep = AsyncMock()
        session = FakeSession([FakeResponse(429), FakeResponse(429), FakeResponse(429)])
        client = self._make_client(session, max_retries=2, sleep=sleep)

        with self.assertRaises(AviasalesError):
            await client.fetch_min_price(
                "MOW", "LED", date(2026, 3, 10), date(2026, 3, 15)
            )

        self.assertEqual(len(session.calls), 3)
        self.assertEqual(sleep.await_count, 2)

    async def test_fetch_min_price_does_not_retry_on_400(self) -> None:
        sleep = AsyncMock()
        session = FakeSession([FakeResponse(400, {"success": False})])
        client = self._make_client(session, sleep=sleep)

        with self.assertRaises(AviasalesError):
            await client.fetch_min_price(
                "MOW", "LED", date(2026, 3, 10), date(2026, 3, 15)
            )

        self.assertEqual(len(session.calls), 1)
        self.assertEqual(sleep.await_count, 0)

    async def test_fetch_min_price_retries_on_timeout(self) -> None:
        sleep = AsyncMock()
        session = FakeSession(
            [TimeoutError(), FakeResponse(200, success_payload(42000))]
        )
        client = self._make_client(session, sleep=sleep)

        result = await client.fetch_min_price(
            "MOW", "LED", date(2026, 3, 10), date(2026, 3, 15)
        )

        self.assertEqual(result, 42000)
        self.assertEqual(len(session.calls), 2)
        self.assertEqual(sleep.await_count, 1)

    async def test_fetch_min_price_raises_on_api_error(self) -> None:
        payload = {"success": False, "data": {}, "error": "bad token"}
        session = FakeSession([FakeResponse(200, payload)])
        client = self._make_client(session)

        with self.assertRaises(AviasalesError):
            await client.fetch_min_price(
                "MOW", "LED", date(2026, 3, 10), date(2026, 3, 15)
            )

    async def test_success_records_ok_and_duration_metrics(self) -> None:
        session = FakeSession([FakeResponse(200, success_payload(42000))])
        client = self._make_client(session)
        before_ok = metric_value("aviasales_requests_total", {"result": "ok"})
        before_duration = metric_value("aviasales_request_duration_seconds_count")

        await client.fetch_min_price(
            "MOW", "LED", date(2026, 3, 10), date(2026, 3, 15)
        )

        self.assertEqual(
            metric_value("aviasales_requests_total", {"result": "ok"}) - before_ok, 1
        )
        self.assertEqual(
            metric_value("aviasales_request_duration_seconds_count") - before_duration,
            1,
        )

    async def test_no_data_records_no_data_metric(self) -> None:
        payload = {"success": True, "data": [], "error": None}
        session = FakeSession([FakeResponse(200, payload)])
        client = self._make_client(session)
        before = metric_value("aviasales_requests_total", {"result": "no_data"})

        result = await client.fetch_min_price(
            "MOW", "LED", date(2026, 3, 10), date(2026, 3, 15)
        )

        self.assertIsNone(result)
        self.assertEqual(
            metric_value("aviasales_requests_total", {"result": "no_data"}) - before,
            1,
        )

    async def test_api_error_records_error_metric(self) -> None:
        payload = {"success": False, "data": {}, "error": "bad token"}
        session = FakeSession([FakeResponse(200, payload)])
        client = self._make_client(session)
        before = metric_value("aviasales_requests_total", {"result": "error"})

        with self.assertRaises(AviasalesError):
            await client.fetch_min_price(
                "MOW", "LED", date(2026, 3, 10), date(2026, 3, 15)
            )

        self.assertEqual(
            metric_value("aviasales_requests_total", {"result": "error"}) - before,
            1,
        )

    async def test_429_retry_records_retry_metric(self) -> None:
        sleep = AsyncMock()
        session = FakeSession(
            [FakeResponse(429), FakeResponse(200, success_payload(42000))]
        )
        client = self._make_client(session, sleep=sleep)
        before = metric_value("aviasales_retries_total")

        await client.fetch_min_price(
            "MOW", "LED", date(2026, 3, 10), date(2026, 3, 15)
        )

        self.assertEqual(metric_value("aviasales_retries_total") - before, 1)

    async def test_timeout_retry_records_retry_metric(self) -> None:
        sleep = AsyncMock()
        session = FakeSession(
            [TimeoutError(), FakeResponse(200, success_payload(42000))]
        )
        client = self._make_client(session, sleep=sleep)
        before = metric_value("aviasales_retries_total")

        await client.fetch_min_price(
            "MOW", "LED", date(2026, 3, 10), date(2026, 3, 15)
        )

        self.assertEqual(metric_value("aviasales_retries_total") - before, 1)

    def test_aviasales_client_defaults_use_config_constants(self) -> None:
        params = inspect.signature(AviasalesClient.__init__).parameters

        self.assertEqual(params["url"].default, DEFAULT_AVIASALES_URL)
        self.assertEqual(
            params["timeout_seconds"].default, DEFAULT_REQUEST_TIMEOUT_SECONDS
        )
        self.assertEqual(params["max_retries"].default, DEFAULT_MAX_RETRIES)
        self.assertEqual(
            params["base_delay_seconds"].default, DEFAULT_RETRY_BASE_DELAY_SECONDS
        )
