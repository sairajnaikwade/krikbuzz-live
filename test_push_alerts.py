import asyncio
import os
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from requests import Response

import ai
import push_alerts
import server


def subscription(endpoint):
    key = ec.generate_private_key(ec.SECP256R1()).public_key()
    point = key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return {
        "endpoint": endpoint,
        "keys": {
            "p256dh": push_alerts.encode(point),
            "auth": push_alerts.encode(os.urandom(16)),
        },
    }


class PushAlerts(unittest.TestCase):
    def test_endpoint_allowlist(self):
        self.assertTrue(
            push_alerts.trusted_endpoint("https://fcm.googleapis.com/fcm/send/example")
        )
        for endpoint in (
            "http://fcm.googleapis.com/fcm/send/example",
            "https://fcm.googleapis.com.evil.example/push",
            "https://fcm.googleapis.com@127.0.0.1/push",
            "https://127.0.0.1/push",
            "https://fcm.googleapis.com:8080/push",
        ):
            self.assertFalse(push_alerts.trusted_endpoint(endpoint), endpoint)

    def test_real_encryption_with_mocked_push_service(self):
        sub = subscription("https://fcm.googleapis.com/fcm/send/mock")
        response = Response()
        response.status_code = 201
        with patch.dict(
            os.environ,
            PUSH_PRIVATE_KEY=push_alerts.make_key(),
            PUSH_SUBJECT="mailto:qa@example.test",
        ), patch.object(
            push_alerts.NoRedirectSession, "post", return_value=response
        ) as post:
            self.assertFalse(push_alerts.send(sub, {"seq": 1, "body": "Wicket test"}))
            self.assertEqual(post.call_count, 1)
            headers = post.call_args.kwargs["headers"]
            self.assertEqual(headers["content-encoding"], "aes128gcm")
            self.assertIn("vapid", headers["authorization"].lower())
            self.assertNotIn(b"Wicket test", post.call_args.kwargs["data"])

    def test_opt_in_wicket_delivery_and_expiry(self):
        valid = subscription("https://fcm.googleapis.com/fcm/send/mock")
        stale = subscription("https://updates.push.services.mozilla.com/wpush/v2/mock")
        sent = []

        def deliver(sub, payload):
            sent.append((sub, payload))
            return sub["endpoint"] == stale["endpoint"]

        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ,
            DB_PATH=tmp + "/push.sqlite",
            ADMIN_EMAIL="",
            PUSH_PRIVATE_KEY=push_alerts.make_key(),
            PUSH_SUBJECT="mailto:qa@example.test",
        ), patch.object(ai, "KEY", None), patch(
            "cricket.choices", return_value=["1"]
        ), patch.object(
            push_alerts, "send", side_effect=deliver
        ), TestClient(
            server.app
        ) as client:
            base = "/api/matches/demo/push/"
            config = client.get(base + "config").json()
            self.assertTrue(config["enabled"])
            self.assertEqual(len(push_alerts.decode(config["publicKey"])), 65)
            bad = subscription("https://127.0.0.1/private")
            self.assertEqual(client.post(base + "subscribe", json=bad).status_code, 422)
            self.assertEqual(
                client.post(base + "subscribe", json=valid).status_code, 200
            )
            self.assertEqual(
                client.post(base + "subscribe", json=stale).status_code, 200
            )
            self.assertEqual(
                client.post(base + "subscribe", json=valid).status_code, 200
            )

            async def exercise():
                server.tick()
                await asyncio.sleep(0.05)
                self.assertEqual(sent, [])
                with patch("cricket.choices", return_value=["W"]):
                    wicket = server.tick()
                for _ in range(100):
                    if (
                        len(sent) == 2
                        and server.one("SELECT count(*) FROM push_subscriptions")[0]
                        == 1
                    ):
                        break
                    await asyncio.sleep(0.01)
                self.assertEqual(len(sent), 2)
                self.assertTrue(all(p["seq"] == wicket["seq"] for _, p in sent))
                self.assertIsNone(
                    server.one(
                        "SELECT 1 FROM push_subscriptions WHERE endpoint=?",
                        stale["endpoint"],
                    )
                )

            client.portal.call(exercise)
            self.assertEqual(
                client.post(base + "unsubscribe", json=valid).status_code, 200
            )

            async def count():
                return server.one("SELECT count(*) FROM push_subscriptions")[0]

            self.assertEqual(client.portal.call(count), 0)

    def test_disabled_by_default(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ,
            DB_PATH=tmp + "/push.sqlite",
            ADMIN_EMAIL="",
            PUSH_PRIVATE_KEY="",
            PUSH_SUBJECT="",
        ), patch.object(ai, "KEY", None), TestClient(server.app) as client:
            base = "/api/matches/demo/push/"
            self.assertFalse(client.get(base + "config").json()["enabled"])
            self.assertEqual(
                client.post(
                    base + "subscribe",
                    json=subscription("https://fcm.googleapis.com/fcm/send/mock"),
                ).status_code,
                503,
            )
