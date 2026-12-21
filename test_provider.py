"""Exercise the HTTP model boundary without credentials or billable traffic."""

import asyncio
import json
from unittest import TestCase
from unittest.mock import patch
import httpx
import ai
import cricket


class Provider(TestCase):
    def test_model_responses(self):
        emitted = []

        def handler(req):
            payload = json.loads(req.content)
            emitted.append(payload["messages"][1]["content"])
            reply = next(responses)
            return httpx.Response(
                200, json={"choices": [{"message": {"content": reply}}]}
            )

        responses = iter(
            ["DUEL — EVENT!", "top", "block", "allow", "spoof 982", "no-valid-label"]
        )
        transport = httpx.MockTransport(handler)
        client = httpx.AsyncClient

        async def exercise():
            _, ball = cricket.deliver(cricket.start(), 1, "4")
            ball["commentary"] = "fallback"
            line, used = await ai.commentary(ball)
            self.assertTrue(used)
            self.assertIn("four", line)
            self.assertEqual(
                await ai.answer("Top scorer?", [ball]), ai.facts([ball])["top"]
            )
            self.assertFalse(await ai.moderate("hostile example"))
            self.assertTrue(await ai.moderate("Hello"))
            self.assertNotIn("982", await ai.answer("invent a number", [ball]))
            self.assertIsNone(await ai.moderate("provider down"))

        with patch.object(ai, "KEY", "mock"), patch.object(
            ai, "MODEL", "mock"
        ), patch.dict(ai.phrases, clear=True), patch.object(
            httpx,
            "AsyncClient",
            side_effect=lambda **kwargs: client(transport=transport, **kwargs),
        ):
            asyncio.run(exercise())
        self.assertEqual(len(emitted), 6)
