"""Exercise the HTTP model boundary without credentials or billable traffic."""

import asyncio
import json
from collections import deque
from unittest import TestCase
from unittest.mock import patch
import httpx
import ai
import cricket


class Provider(TestCase):
    def setUp(self):
        patcher = patch.object(ai, "blocked_until", 0.0)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ("requests", "background_requests"):
            patcher = patch.object(ai, name, deque())
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_nvidia_payload_and_budget(self):
        with patch.object(
            ai, "URL", "https://integrate.api.nvidia.com/v1/chat/completions"
        ), patch.object(ai, "MODEL", "nvidia/nemotron-3-nano-30b-a3b"), patch.object(
            ai, "MAX_RPM", 4
        ):
            self.assertEqual(
                ai.payload("task", {})["chat_template_kwargs"],
                {"enable_thinking": False},
            )
            self.assertTrue(ai.reserve_request(True))
            self.assertTrue(ai.reserve_request(True))
            self.assertFalse(ai.reserve_request(True))
            self.assertTrue(ai.reserve_request(False))
            self.assertTrue(ai.reserve_request(False))
            self.assertFalse(ai.reserve_request(False))
            with patch.object(ai.time, "monotonic", return_value=ai.requests[-1] + 61):
                self.assertTrue(ai.reserve_request(True))
        with patch.object(ai, "URL", "https://api.openai.com/v1/chat/completions"):
            self.assertNotIn("chat_template_kwargs", ai.payload("task", {}))

    def test_answer_and_moderation_sources(self):
        _, ball = cricket.deliver(cricket.start(), 1, "4")

        async def exercise():
            with patch.object(ai, "choose", return_value="top"):
                answer, source = await ai.answer_details(
                    "Who is the top scorer?", [ball]
                )
                self.assertIn("4 runs", answer)
                self.assertEqual(source, "model")
            with patch.object(ai, "choose", return_value=None):
                answer, source = await ai.answer_details(
                    "Who is the top scorer?", [ball]
                )
                self.assertIn("4 runs", answer)
                self.assertEqual(source, "local")
                self.assertEqual(
                    await ai.moderate_details("Hello"), (None, "unavailable")
                )
            with patch.object(ai, "choose", return_value="allow"):
                self.assertEqual(
                    await ai.moderate_details("Good shot!"), (True, "model")
                )

        with patch.object(ai, "KEY", "mock"), patch.object(ai, "MODEL", "mock"):
            asyncio.run(exercise())

    def test_provider_429_fails_closed_for_chat(self):
        transport = httpx.MockTransport(lambda req: httpx.Response(429))
        client = httpx.AsyncClient
        with patch.object(ai, "KEY", "mock"), patch.object(
            ai, "MODEL", "mock"
        ), patch.object(
            httpx,
            "AsyncClient",
            side_effect=lambda **kw: client(transport=transport, **kw),
        ):
            self.assertEqual(
                asyncio.run(ai.moderate_details("Good shot")), (None, "unavailable")
            )

    def test_provider_410_pauses_until_cooldown_expires(self):
        calls = []

        def handler(req):
            calls.append(req)
            return httpx.Response(410)

        transport = httpx.MockTransport(handler)
        client = httpx.AsyncClient

        async def exercise():
            self.assertIsNone(await ai.generate("task", {}, background=True))
            self.assertIsNone(await ai.generate("task", {}))
            self.assertEqual(len(calls), 1)
            with patch.object(ai.time, "monotonic", return_value=ai.blocked_until + 1):
                self.assertIsNone(await ai.generate("task", {}))
            self.assertEqual(len(calls), 2)

        with patch.object(ai, "KEY", "mock"), patch.object(
            ai, "MODEL", "mock"
        ), patch.object(
            httpx,
            "AsyncClient",
            side_effect=lambda **kw: client(transport=transport, **kw),
        ):
            asyncio.run(exercise())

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
