"""Compare the primary and secondary socket streams without writing data."""
import json
import sys
from contextlib import ExitStack
import httpx
from websockets.sync.client import connect


def run(primary, secondary):
    url = primary.rstrip("/") + "/api/matches"
    def seq():
        return httpx.get(url, trust_env=False).raise_for_status().json()["matches"][0]["score"]["seq"]

    cursor = max(0, seq() - 2)
    with ExitStack() as stack:
        sockets = []
        for origin in (primary, secondary):
            ws = origin.rstrip("/").replace("http", "ws", 1)
            sockets.append(stack.enter_context(connect(
                f"{ws}/ws?matchId=demo&since={cursor}", proxy=None)))
        watermark = seq()
        for n in range(cursor + 1, watermark + 5):
            pair = []
            for sock in sockets:
                while True:
                    event = json.loads(sock.recv(timeout=10))
                    if event["type"] == "ball":
                        break
                pair.append(tuple(event[k] for k in ("seq","innings","code","total","wickets","ts")))
            if pair[0] != pair[1] or pair[0][0] != n:
                raise RuntimeError(f"Expected matching delivery {n}: {pair}")
            print("PASS", n, "live" if n > watermark else "replay")


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
