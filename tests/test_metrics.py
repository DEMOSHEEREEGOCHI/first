import re
import unittest

import aiohttp
from aiohttp.test_utils import TestClient, TestServer

from services.metrics import (
    create_metrics_app,
    inc_aviasales_retry,
    inc_command,
    observe_check,
    record_aviasales_request,
    set_last_check_timestamp,
    start_metrics_server,
    stop_metrics_server,
)


class MetricsTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.client = TestClient(TestServer(create_metrics_app()))
        await self.client.start_server()

    async def asyncTearDown(self) -> None:
        await self.client.close()

    async def _metrics_text(self) -> str:
        response = await self.client.get("/metrics")
        self.assertEqual(response.status, 200, msg="GET /metrics must return 200")
        return await response.text()

    async def test_healthz_returns_ok(self) -> None:
        response = await self.client.get("/healthz")

        self.assertEqual(response.status, 200, msg="GET /healthz must return 200")
        self.assertEqual((await response.text()).strip(), "ok")

    async def test_metrics_endpoint_exposes_metric_names(self) -> None:
        response = await self.client.get("/metrics")

        self.assertEqual(response.status, 200, msg="GET /metrics must return 200")
        self.assertIn("text/plain", response.headers.get("Content-Type", ""))
        text = await response.text()
        for name in (
            "bot_commands_total",
            "bot_check_total",
            "bot_check_duration_seconds",
            "bot_last_check_timestamp_seconds",
            "aviasales_requests_total",
            "aviasales_retries_total",
            "aviasales_request_duration_seconds",
        ):
            self.assertIn(name, text)

    async def test_inc_command_increments_counter(self) -> None:
        inc_command("test_command")

        text = await self._metrics_text()

        self.assertIn('bot_commands_total{command="test_command"} 1.0', text)

    async def test_observe_check_counts_outcome_and_duration(self) -> None:
        observe_check("test_outcome", 0.25)

        text = await self._metrics_text()

        self.assertIn('bot_check_total{outcome="test_outcome"} 1.0', text)
        self.assertIn("bot_check_duration_seconds_count", text)
        self.assertIn("bot_check_duration_seconds_sum", text)

    async def test_aviasales_metrics_are_recorded(self) -> None:
        record_aviasales_request("test_result", 0.1)
        inc_aviasales_retry()

        text = await self._metrics_text()

        self.assertIn('aviasales_requests_total{result="test_result"} 1.0', text)
        self.assertRegex(text, re.compile(r"aviasales_retries_total [1-9]\d*(\.\d+)?"))
        self.assertIn("aviasales_request_duration_seconds_count", text)

    async def test_set_last_check_timestamp_sets_gauge(self) -> None:
        set_last_check_timestamp(1700000000.0)

        text = await self._metrics_text()

        match = re.search(
            r"^bot_last_check_timestamp_seconds\s+([0-9.eE+-]+)$", text, re.MULTILINE
        )
        self.assertIsNotNone(match, msg="last check timestamp metric must be present")
        assert match is not None
        self.assertAlmostEqual(float(match.group(1)), 1700000000.0, places=0)

    async def test_start_metrics_server_serves_metrics_and_healthz(self) -> None:
        runner = await start_metrics_server(host="127.0.0.1", port=0)
        self.assertIsNotNone(runner, msg="start_metrics_server must return runner")
        assert runner is not None
        try:
            port = runner.addresses[0][1]
            async with aiohttp.ClientSession() as session:
                async with session.get(f"http://127.0.0.1:{port}/healthz") as response:
                    self.assertEqual(response.status, 200)
                async with session.get(f"http://127.0.0.1:{port}/metrics") as response:
                    self.assertEqual(response.status, 200)
        finally:
            await stop_metrics_server(runner)

    async def test_stop_metrics_server_cleans_up_runner(self) -> None:
        runner = await start_metrics_server(host="127.0.0.1", port=0)
        self.assertIsNotNone(runner, msg="start_metrics_server must return runner")
        assert runner is not None
        port = runner.addresses[0][1]

        await stop_metrics_server(runner)

        async with aiohttp.ClientSession() as session:
            with self.assertRaises(aiohttp.ClientError):
                async with session.get(f"http://127.0.0.1:{port}/healthz"):
                    pass
