import asyncio
import time
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import ai
import cricket
import server


class DeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_timer_accounts_for_tick_cost(self):
        now = [0.0]
        delays = []

        async def sleep(seconds):
            delays.append(seconds)
            now[0] += seconds
            if len(delays) == 3:
                raise asyncio.CancelledError

        def tick():
            now[0] += 0.4

        loop = MagicMock()
        loop.time.side_effect = lambda: now[0]
        with patch.object(server, "asyncio") as runtime, patch.object(server, "tick", tick):
            runtime.get_running_loop.return_value = loop
            runtime.sleep = sleep
            with self.assertRaises(asyncio.CancelledError):
                await server.simulate()
        self.assertAlmostEqual(delays[0], 2.5)
        self.assertAlmostEqual(delays[1], 2.1)
        self.assertAlmostEqual(delays[2], 2.1)

    async def test_retry_updates_same_ball_once(self):
        _, ball = cricket.deliver(cricket.start(), 12, "4")
        ball.update(ai=False, commentary="fallback")
        cache = [ball.copy()]
        with patch.object(server, "db", MagicMock(), create=True) as db, patch.object(
            server, "recent_events", cache
        ), patch.object(server, "broadcast") as send, patch.object(
            ai, "commentary", AsyncMock(side_effect=[("fallback", False), ("four!", True)])
        ), patch.object(asyncio, "sleep", AsyncMock()) as wait:
            await server.enrich(ball)
            wait.assert_awaited_once_with(12)
            db.execute.assert_called_once()
            self.assertTrue(cache[0]["ai"])
            send.assert_called_once_with(dict(type="commentary", seq=12, commentary="four!"))

    async def test_warm_template_uses_current_facts_without_network(self):
        _, ball = cricket.deliver(cricket.start(), 1, "4")
        with patch.dict(ai.phrases, {("4", False): (time.monotonic(), "EVENT! SCORE")}, clear=True), patch.object(
            ai, "KEY", "mock"
        ), patch.object(ai, "MODEL", "mock"), patch.object(ai, "generate") as generate:
            self.assertIn("Mumbai 4/0", ai.cached_commentary(ball))
            self.assertIsNone(ai.cached_commentary(dict(ball, ended=True)))
            generate.assert_not_called()
