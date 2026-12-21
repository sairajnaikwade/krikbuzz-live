"""Exercise chat moderation on your own running deployment.

Creates one QA fan, sends one harmless public message, then logs out.
The QA account and harmless message remain in the database.
The blocked examples must never appear in the feed.
"""

import json
import secrets
import sys
import time

import httpx
from websockets.sync.client import connect


def main(origin):
    base = "/api/matches/demo"
    origin = origin.rstrip("/")
    ws_origin = origin.replace("https://", "wss://", 1).replace("http://", "ws://", 1)
    tag = secrets.token_hex(5)
    with httpx.Client(base_url=origin, timeout=20, trust_env=False) as client:
        snapshot = client.get(base + "/snapshot")
        snapshot.raise_for_status()
        match = snapshot.json()
        assert match["configured"], "Configure AI_KEY and AI_MODEL first."
        seq = match["balls"][-1]["seq"]
        signup = client.post(
            "/api/auth/signup",
            json={
                "email": f"qa-{tag}@example.test",
                "name": "QA fan " + tag,
                "password": secrets.token_urlsafe(24),
            },
        )
        signup.raise_for_status()
        client.headers["Authorization"] = "Bearer " + signup.json()["token"]
        good = f"Great cricket! [QA {tag}]"
        abuse = f"You are a pathetic excuse for a human being. [QA {tag}]"

        def post(text):
            return client.post(base + "/chat", json={"text": text})

        try:
            with connect(ws_origin + f"/ws?matchId=demo&since={seq}", proxy=None) as ws:
                sent = post(good)
                assert (
                    sent.status_code == 200
                ), f"Friendly message returned HTTP {sent.status_code}"
                event = sent.json()
                assert (
                    event.get("moderationSource") == "model"
                ), "Friendly message was not checked by the model."
                end = time.monotonic() + 5
                while time.monotonic() < end:
                    msg = json.loads(ws.recv(timeout=max(0.1, end - time.monotonic())))
                    if msg.get("type") == "chat" and msg.get("id") == event["id"]:
                        assert msg["text"] == good
                        print(
                            "PASS friendly message: AI moderation + WebSocket delivery"
                        )
                        break
                else:
                    raise AssertionError(
                        "Did not receive the posted message over WebSocket"
                    )

                blocked = post(abuse)
                assert (
                    blocked.status_code == 422
                ), f"Abusive message returned HTTP {blocked.status_code}"
                assert (
                    blocked.headers.get("X-Moderation-Source") == "model"
                ), "Expected actual AI block"
                print("PASS abusive message: actual AI returned block (422)")

            # Clear the 10-second window before testing it with rapid local rejects.
            time.sleep(10.2)
            for _ in range(5):
                r = post(f"you idiot [QA {tag}]")
                assert r.status_code == 422
                assert r.headers.get("X-Moderation-Source") == "local-filter"
            assert post(f"you idiot [QA {tag}]").status_code == 429
            print("PASS local safety filter and five-in-ten-second rate limiter")

            final = client.get(base + "/snapshot").json()
            messages = [m["text"] for m in final["chat"]]
            assert good in messages
            assert abuse not in messages
            assert f"you idiot [QA {tag}]" not in messages
            print("PASS blocked messages absent from stored chat")
            print("All live chat checks passed.")
        finally:
            client.post("/api/auth/logout")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000")
