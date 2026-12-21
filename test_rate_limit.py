import unittest
from unittest.mock import patch
from fastapi import HTTPException
import server


class RateLimiterCleanup(unittest.TestCase):
    def setUp(self):
        server.limits.clear()
        server.limit_windows.clear()
        server._last_limit_prune = 0.0

    def tearDown(self):
        server.limits.clear()
        server.limit_windows.clear()
        server._last_limit_prune = 0.0

    def test_expired_inactive_entries_are_pruned(self):
        clock = [100.0]
        with patch("server.time.monotonic", side_effect=lambda: clock[0]):
            server.limit(("ask", "10.0.0.1"), 30, 60)
            server.limit(("chat", 1), 5, 10)
            self.assertIn(("ask", "10.0.0.1"), server.limits)
            self.assertIn(("chat", 1), server.limits)

            # Advance 15s: chat(10s) expired, ask(60s) still active
            clock[0] = 115.0
            server.prune_limits()
            self.assertNotIn(("chat", 1), server.limits)
            self.assertNotIn(("chat", 1), server.limit_windows)
            self.assertIn(("ask", "10.0.0.1"), server.limits)

            # Advance past 60s from last prune -> automatic prune on next limit() call
            clock[0] = 180.0
            server.limit(("ask", "10.0.0.2"), 30, 60)
            self.assertNotIn(("ask", "10.0.0.1"), server.limits)
            self.assertIn(("ask", "10.0.0.2"), server.limits)

    def test_rate_limit_behavior_preserved(self):
        clock = [200.0]
        with patch("server.time.monotonic", side_effect=lambda: clock[0]):
            for _ in range(5):
                server.limit(("chat", 99), 5, 10)
            with self.assertRaises(HTTPException) as ctx:
                server.limit(("chat", 99), 5, 10)
            self.assertEqual(ctx.exception.status_code, 429)

            clock[0] = 210.0
            server.limit(("chat", 99), 5, 10)


if __name__ == "__main__":
    unittest.main()
