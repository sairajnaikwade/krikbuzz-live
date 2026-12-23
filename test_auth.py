"""Local, isolated authentication regression tests."""

import os
import secrets
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import ai
import server


class AuthSecurity(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                DB_PATH=temp + "/auth.sqlite",
                ADMIN_EMAIL="",
                KRIK_POSTGRES_URL="",
                REQUIRE_POSTGRES="0",
                KRIK_REDIS_URL="",
                PUSH_PRIVATE_KEY="",
            )
        )
        self.enterContext(patch.object(ai, "KEY", None))
        self.client = self.enterContext(TestClient(server.app))
        self.fan = dict(
            email="fan@example.test", name="Fan", password=secrets.token_urlsafe()
        )

    def test_validation_never_echoes_credentials(self):
        for route in ("signup", "login"):
            password = "x" * 129
            r = self.client.post(
                "/api/auth/" + route, json=dict(self.fan, password=password)
            )
            self.assertEqual(r.status_code, 422)
            self.assertNotIn(password, r.text)
            self.assertEqual(r.headers["cache-control"], "no-store")

    def test_session_expiry_and_cache_policy(self):
        for route in ("signup", "login"):
            r = self.client.post("/api/auth/" + route, json=self.fan)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.headers["cache-control"], "no-store")
        headers = {"Authorization": "Bearer " + r.json()["token"]}

        async def expire():
            with server.db:
                server.db.execute("UPDATE sessions SET expiry=0")

        self.client.portal.call(expire)
        r = self.client.get("/api/matches/demo/predictions", headers=headers)
        self.assertEqual(r.status_code, 401)

    def test_login_limit_case_insensitive_and_scoped(self):
        with patch.object(server, "digest", return_value="unused") as digest:
            for _ in range(10):
                self.assertEqual(
                    self.client.post("/api/auth/login", json=self.fan).status_code, 401
                )
            upper = dict(self.fan, email=self.fan["email"].upper())
            self.assertEqual(
                self.client.post("/api/auth/login", json=upper).status_code, 429
            )
            self.assertEqual(digest.call_count, 10)
            other = dict(self.fan, email="other@example.test")
            self.assertEqual(
                self.client.post("/api/auth/login", json=other).status_code, 401
            )
