import asyncio
import os
import secrets
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
import httpx
import ai
import cricket as c


class PredictionIntegrity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "pred.sqlite")
        self.pw = secrets.token_urlsafe(12)

    def tearDown(self):
        self.tmp.cleanup()

    def _signup(self, client, email, name):
        r = client.post(
            "/api/auth/signup",
            json={"email": email, "password": self.pw, "name": name},
        )
        self.assertEqual(r.status_code, 200)
        return {"Authorization": "Bearer " + r.json()["token"]}

    def test_bucket_boundaries_and_10_3_0_scoring(self):
        self.assertEqual(c.bucket(0), "0-5")
        self.assertEqual(c.bucket(5), "0-5")
        self.assertEqual(c.bucket(6), "6-10")
        self.assertEqual(c.bucket(10), "6-10")
        self.assertEqual(c.bucket(11), "11+")

        self.assertEqual([c.points("0-5", r) for r in (0, 5, 6, 10, 11)], [10, 10, 3, 3, 0])
        self.assertEqual([c.points("6-10", r) for r in (0, 5, 6, 10, 11)], [3, 3, 10, 10, 3])
        self.assertEqual([c.points("11+", r) for r in (0, 5, 6, 10, 11)], [0, 0, 3, 3, 10])

    def test_first_delivery_lock_including_illegal_ball_and_duplicates(self):
        with patch.dict(os.environ, DB_PATH=self.db_path), patch.object(
            ai, "KEY", None
        ), patch("cricket.choices", return_value=["Wd"]):
            import server

            with TestClient(server.app) as client:
                # Startup tick() delivered a Wd in innings 1, over 1 -> over 1 is locked.
                fan = self._signup(client, "fan1@example.test", "Fan One")
                locked = client.post(
                    "/api/matches/demo/predictions",
                    json={"innings": 1, "over": 1, "bucket": "0-5"},
                    headers=fan,
                )
                self.assertEqual(locked.status_code, 409)

                # Over 2 is open
                ok = client.post(
                    "/api/matches/demo/predictions",
                    json={"innings": 1, "over": 2, "bucket": "0-5"},
                    headers=fan,
                )
                self.assertEqual(ok.status_code, 200)

                # Duplicate rejected
                dup = client.post(
                    "/api/matches/demo/predictions",
                    json={"innings": 1, "over": 2, "bucket": "6-10"},
                    headers=fan,
                )
                self.assertEqual(dup.status_code, 409)

                # Finish over 1 (6 legal balls) -> over 2 is STILL open until first ball of over 2
                with patch("cricket.choices", return_value=["0"]):
                    async def finish_over_1():
                        for _ in range(6):
                            server.tick()

                    client.portal.call(finish_over_1)
                fan2 = self._signup(client, "fan2@example.test", "Fan Two")
                still_open = client.post(
                    "/api/matches/demo/predictions",
                    json={"innings": 1, "over": 2, "bucket": "6-10"},
                    headers=fan2,
                )
                self.assertEqual(still_open.status_code, 200)

                # First delivery of over 2 is an illegal ball (Wd) -> over 2 immediately locks
                client.portal.call(lambda: asyncio.sleep(0) if False else _async_tick(server))
                locked_by_wd = client.post(
                    "/api/matches/demo/predictions",
                    json={"innings": 1, "over": 2, "bucket": "11+"},
                    headers=self._signup(client, "fan3@example.test", "Fan Three"),
                )
                self.assertEqual(locked_by_wd.status_code, 409)

    def test_concurrent_duplicate_requests(self):
        with patch.dict(os.environ, DB_PATH=self.db_path), patch.object(
            ai, "KEY", None
        ), patch("cricket.choices", return_value=["1"]):
            import server

            async def run_concurrent():
                async with server.app.router.lifespan_context(server.app):
                    transport = httpx.ASGITransport(app=server.app)
                    async with httpx.AsyncClient(
                        transport=transport, base_url="http://test"
                    ) as ac:
                        r = await ac.post(
                            "/api/auth/signup",
                            json={
                                "email": "race@example.test",
                                "password": self.pw,
                                "name": "Racer",
                            },
                        )
                        headers = {"Authorization": "Bearer " + r.json()["token"]}
                        payload = {"innings": 1, "over": 2, "bucket": "6-10"}
                        resps = await asyncio.gather(
                            *(
                                ac.post(
                                    "/api/matches/demo/predictions",
                                    json=payload,
                                    headers=headers,
                                )
                                for _ in range(5)
                            )
                        )
                        codes = sorted(x.status_code for x in resps)
                        self.assertEqual(codes, [200, 409, 409, 409, 409])

            asyncio.run(run_concurrent())

    def test_multiple_fans_early_termination_cancelled_future_and_persistence(self):
        with patch.dict(os.environ, DB_PATH=self.db_path), patch.object(
            ai, "KEY", None
        ), patch("cricket.choices", return_value=["1"]):
            import server

            with TestClient(server.app) as client:
                f1 = self._signup(client, "a@example.test", "Alpha")
                f2 = self._signup(client, "b@example.test", "Beta")
                f3 = self._signup(client, "c@example.test", "Gamma")

                # Over 2 will score 0 runs (bucket 0-5)
                self.assertEqual(
                    client.post(
                        "/api/matches/demo/predictions",
                        json={"innings": 1, "over": 2, "bucket": "0-5"},
                        headers=f1,
                    ).status_code,
                    200,
                )
                self.assertEqual(
                    client.post(
                        "/api/matches/demo/predictions",
                        json={"innings": 1, "over": 2, "bucket": "6-10"},
                        headers=f2,
                    ).status_code,
                    200,
                )
                self.assertEqual(
                    client.post(
                        "/api/matches/demo/predictions",
                        json={"innings": 1, "over": 2, "bucket": "11+"},
                        headers=f3,
                    ).status_code,
                    200,
                )

                # Advance through over 2 (5 wickets in over 1 + 6 dot balls in over 2)
                with patch("cricket.choices", return_value=["W"]):
                    async def finish_over_1_with_wickets():
                        for _ in range(5):
                            server.tick()

                    client.portal.call(finish_over_1_with_wickets)

                with patch("cricket.choices", return_value=["0"]):
                    async def to_end_of_over2():
                        for _ in range(6):
                            server.tick()

                    client.portal.call(to_end_of_over2)

                lb = client.get("/api/matches/demo/leaderboard").json()["leaderboard"]
                self.assertEqual(
                    [(x["name"], x["points"]) for x in lb],
                    [("Alpha", 10), ("Beta", 3), ("Gamma", 0)],
                )

                # Pick over 3, then force early innings termination in over 2? Wait: over 2 ended,
                # so let's advance 1 ball into over 3, pick over 4, then bowl 10 wickets in over 3!
                async def start_over3():
                    server.tick()

                client.portal.call(start_over3)
                self.assertEqual(
                    client.post(
                        "/api/matches/demo/predictions",
                        json={"innings": 1, "over": 4, "bucket": "0-5"},
                        headers=f1,
                    ).status_code,
                    200,
                )

                # End innings 1 early with remaining 5 wickets during over 3
                with patch("cricket.choices", return_value=["W"]):
                    async def all_out():
                        for _ in range(5):
                            server.tick()

                    client.portal.call(all_out)

                # Future pick for over 4 should be cancelled (deleted)
                picks_f1 = client.get("/api/matches/demo/predictions", headers=f1).json()
                self.assertEqual(len(picks_f1), 1)
                self.assertEqual(picks_f1[0]["over"], 2)

            # Restart persistence: open a new TestClient against the same DB
            with TestClient(server.app) as client2:
                lb2 = client2.get("/api/matches/demo/leaderboard").json()["leaderboard"]
                self.assertEqual(
                    [(x["name"], x["points"]) for x in lb2],
                    [("Alpha", 10), ("Beta", 3), ("Gamma", 0)],
                )
                r = client2.post(
                    "/api/auth/login",
                    json={"email": "a@example.test", "password": self.pw},
                )
                self.assertEqual(r.status_code, 200)
                picks_after = client2.get(
                    "/api/matches/demo/predictions",
                    headers={"Authorization": "Bearer " + r.json()["token"]},
                ).json()
                self.assertEqual(picks_after[0]["points"], 10)


async def _async_tick(server):
    server.tick()


if __name__ == "__main__":
    unittest.main()
