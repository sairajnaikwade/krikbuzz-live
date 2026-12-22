"""Run on your own deployment. Leaves one QA fan and its score on the board."""
import json
import secrets
import sys
import time

import httpx
from websockets.sync.client import connect

BASE = "/api/matches/demo"


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify(client, origin, uid):
    picks = BASE + "/predictions"
    deadline = time.monotonic() + 140
    while time.monotonic() < deadline:
        match = client.get("/api/matches").raise_for_status().json()["matches"][0]
        ball = match["score"]
        # Leave time for the duplicate check and avoid a chase about to finish.
        if ball["ball"] > 3 or ball["ended"] or (
            ball["target"] and ball["target"] - ball["total"] < 22
        ):
            time.sleep(2)
            continue
        target = match["nextPrediction"]
        pick = dict(target, bucket="6-10")
        url = origin.replace("http", "ws", 1) + "/ws?matchId=demo&since=" + str(ball["seq"])
        with connect(url, proxy=None, open_timeout=15) as ws:
            result = client.post(picks, json=pick)
            if result.status_code == 409 and "locked" in result.text:
                continue
            check(result.raise_for_status().json() == pick, "Unexpected prediction response")
            duplicate = client.post(picks, json=dict(pick, bucket="11+"))
            check(duplicate.status_code == 409 and "already" in duplicate.text,
                  "Duplicate check failed or window closed during request")
            print("PASS prediction accepted, duplicate rejected (409)", target, flush=True)
            cursor = ball["seq"]
            runs = 0
            locked = settled = False
            while time.monotonic() < deadline:
                event = json.loads(ws.recv(timeout=15))
                if event["type"] == "leaderboard" and settled:
                    board = event["leaderboard"]
                    break
                if event["type"] != "ball":
                    continue
                check(event["seq"] == cursor + 1, "Missing or reordered delivery")
                cursor += 1
                if event["innings"] > target["innings"]:
                    check(not locked, "Missing settlement event")
                    print("Innings ended before predicted over. Retrying.")
                    break
                if (event["innings"], event["over"]) != (target["innings"], target["over"]):
                    continue
                if not locked:
                    late = client.post(picks, json=pick)
                    check(late.status_code == 409 and "locked" in late.text,
                          "Started over did not return the lock error")
                    print("PASS over locked after first delivery (409)", flush=True)
                    locked = True
                runs += event["runs"]
                settled = event["overEnded"]
            else:
                raise TimeoutError("No settlement before deadline")
            if not settled:
                continue
            expected = 10 if 6 <= runs <= 10 else 3
            history = client.get(picks).raise_for_status().json()
            check(dict(pick, points=expected) in history, "Wrong saved prediction or points")
            rest = client.get(BASE + "/leaderboard").raise_for_status().json()["leaderboard"]
            for channel, rows in (("WebSocket", board), ("HTTP", rest)):
                row = next((r for r in rows if r["id"] == uid), None)
                check(row is not None, channel + " fan absent from top 100")
                check(row["points"] == expected, channel + " leaderboard points mismatch")
            print(f"PASS {runs} runs, {expected} points. History and both leaderboards agree.")
            return
    raise TimeoutError("No suitable prediction window")


def main(origin):
    with httpx.Client(base_url=origin, timeout=30, trust_env=False) as client:
        client.get("/api/health").raise_for_status()
        tag = secrets.token_hex(5)
        auth = client.post("/api/auth/signup", json={
            "name": "QA fan " + tag, "email": tag + "@example.test",
            "password": secrets.token_urlsafe(24),
        }).raise_for_status().json()
        client.headers["Authorization"] = "Bearer " + auth["token"]
        try:
            verify(client, origin, auth["user"]["id"])
        finally:
            client.post("/api/auth/logout").raise_for_status()


if __name__ == "__main__":
    main(sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8000")
