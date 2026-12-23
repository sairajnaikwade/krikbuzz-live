import os
import tempfile
import unittest
import secrets
import asyncio
from unittest.mock import patch
from fastapi.testclient import TestClient
import ai
import cricket as c


class Engine(unittest.TestCase):
    def test_extras_and_strike(self):
        s = c.start()
        for i, code in enumerate(["Wd", "Nb", "1", "2", "W", "4", "6", "0"]):
            s, b = c.deliver(s, i + 1, code)
        self.assertEqual(
            (b["total"], b["wickets"], b["overs"], b["runRate"], b["extras"]),
            (15, 1, "1.0", 15, 2),
        )
        self.assertEqual(s["pair"], [0, 2])
        self.assertTrue(b["overEnded"])

    def test_chase_and_loop(self):
        s = c.start()
        for n in range(60):
            s, b = c.deliver(s, n + 1, "0")
        self.assertTrue(s["ended"])
        s, b = c.deliver(s, 61, "Wd")
        self.assertEqual((b["target"], b["innings"], b["ended"]), (1, 2, True))
        s, b = c.deliver(s, 62, "4")
        self.assertEqual((b["target"], b["innings"], b["total"]), (None, 3, 4))

    def test_points(self):
        self.assertEqual(
            [c.points("0-5", x) for x in [0, 5, 6, 10, 11]], [10, 10, 3, 3, 0]
        )

    def test_ai_guard(self):
        self.assertFalse(ai.valid_phrase("EVENT — SCORE 999"))
        self.assertFalse(ai.valid_phrase("DUEL — EVENT from Dhoni"))
        self.assertTrue(ai.valid_phrase("DUEL — EVENT! SCORE on the board."))
        s, b = c.deliver(c.start(), 1, "6")
        with patch.object(ai, "choose", return_value="top"):
            self.assertIn("6 runs", asyncio.run(ai.answer("top?", [b])))
        with patch.object(ai, "KEY", "mock"), patch.object(
            ai, "MODEL", "mock"
        ), patch.object(ai, "generate", return_value="DUEL — EVENT!"):
            self.assertEqual(
                asyncio.run(ai.commentary(dict(b, commentary="fallback"))),
                (ai.lines(b)["duel"], True),
            )


class Contract(unittest.TestCase):
    def test_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            password = secrets.token_urlsafe()
            admin = dict(email="admin@example.test", password=password)
            with patch.dict(
                os.environ,
                DB_PATH=tmp + "/test.sqlite",
                ADMIN_EMAIL=admin["email"],
                ADMIN_PASSWORD=password,
            ), patch.object(ai, "KEY", None):
                import server

                with patch("cricket.choices", return_value=["1"]), TestClient(
                    server.app
                ) as client:
                    base = "/api/matches/demo"
                    probe = client.head("/api/health")
                    self.assertEqual(probe.status_code, 200)
                    self.assertEqual(probe.content, b"")
                    with patch.object(server, "one", return_value=None):
                        self.assertEqual(client.head("/api/health").status_code, 503)
                    self.assertEqual(client.get("/api/health").json(), {"status": "ok"})
                    self.assertEqual(
                        client.get("/api/matches").json()["matches"][0]["id"], "demo"
                    )
                    fan = dict(
                        email="fan@example.test",
                        password=password,
                        name="Fan",
                        role="admin",
                    )
                    created = client.post("/api/auth/signup", json=fan).json()
                    self.assertEqual(created["user"]["role"], "fan")

                    def login(data):
                        r = client.post("/api/auth/login", json=data).json()
                        return {"Authorization": "Bearer " + r["token"]}

                    auth = login(fan)
                    root = login(admin)

                    def post(route, body=None, who=auth):
                        return client.post(base + "/" + route, json=body, headers=who)

                    self.assertEqual(post("simulate", who={}).status_code, 401)
                    self.assertEqual(post("simulate").status_code, 403)
                    pick = dict(innings=1, over=2, bucket="6-10")
                    self.assertEqual(post("predictions", pick).status_code, 200)
                    self.assertEqual(post("predictions", pick).status_code, 409)
                    self.assertEqual(
                        post("predictions", dict(pick, over=1)).status_code, 409
                    )
                    with client.websocket_connect("/ws?matchId=demo&since=0") as ws:
                        self.assertEqual(ws.receive_json()["seq"], 1)
                        self.assertEqual(post("simulate", who=root).status_code, 200)
                        self.assertEqual(ws.receive_json()["seq"], 2)
                        for i in range(5):
                            self.assertEqual(
                                post("chat", {"text": "Great shot"}).status_code, 200
                            )
                            self.assertEqual(ws.receive_json()["type"], "chat")
                        self.assertEqual(post("chat", {"text": "Hi"}).status_code, 429)
                        blocked = post("chat", {"text": "you idiot"}, root)
                        self.assertEqual(blocked.status_code, 422)
                        self.assertEqual(
                            blocked.headers["X-Moderation-Source"], "local-filter"
                        )
                        with patch.object(
                            ai, "moderate_details", return_value=(False, "model")
                        ):
                            blocked = post("chat", {"text": "model test"}, root)
                        self.assertEqual(blocked.status_code, 422)
                        self.assertEqual(
                            blocked.headers["X-Moderation-Source"], "model"
                        )
                    self.assertIn(
                        "1 run",
                        post("ask", {"question": "Who is the top scorer?"}).json()[
                            "answer"
                        ],
                    )
                    self.assertIn(
                        "only answer",
                        post("ask", {"question": "Who wins tomorrow?"}).json()[
                            "answer"
                        ],
                    )

                    async def advance():
                        for i in range(10):
                            server.tick()

                    client.portal.call(advance)
                    self.assertEqual(
                        client.get(base + "/leaderboard").json()["leaderboard"][0][
                            "points"
                        ],
                        10,
                    )
                    self.assertEqual(
                        [
                            x["seq"]
                            for x in client.get(base + "/balls?since=9").json()["balls"]
                        ],
                        [10, 11, 12],
                    )
                    with client.websocket_connect("/ws?matchId=demo&since=9") as ws:
                        self.assertEqual(
                            [ws.receive_json()["seq"] for _ in range(3)], [10, 11, 12]
                        )
                    client.post("/api/auth/logout", headers=auth)
                    self.assertEqual(post("chat", {"text": "Hi"}).status_code, 401)


if __name__ == "__main__":
    unittest.main()
