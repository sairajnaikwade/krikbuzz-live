"""Read-only test for a deployment you control. Keep both clocks synchronized."""

import asyncio
import json
import sys
import time
import httpx
import websockets


async def run(origin):
    async with httpx.AsyncClient(trust_env=False, timeout=15) as client:

        async def current():
            r = await client.get(origin + "/api/matches")
            return r.json()["matches"][0]["score"]["seq"]

        def connect(seq):
            return websockets.connect(
                origin.replace("http", "ws", 1) + "/ws?matchId=demo&since=" + str(seq),
                proxy=None,
            )

        async def read(ws):
            while True:
                event = json.loads(await asyncio.wait_for(ws.recv(), 10))
                if event["type"] == "ball":
                    return event["seq"], time.time() * 1000 - event["ts"]

        # Client minus server clock lies between send-server and receive-server.
        # Report raw measurements too. Never silently subtract network latency.
        cursor = await current()
        bounds = []
        for _ in range(5):
            start = time.time_ns() / 1e6
            response = await client.get(origin + "/api/time")
            finish = time.time_ns() / 1e6
            response.raise_for_status()
            stamp = response.json()["ms"]
            bounds.append((start - stamp, finish - stamp))
        low = max(a for a, b in bounds)
        high = min(b for a, b in bounds)
        print(f"Client minus server clock: [{low:.1f}, {high:.1f}] ms")
        cursor = await current()
        sockets = await asyncio.gather(*(connect(cursor) for _ in range(50)))
        try:
            ready = await current()
            samples = []
            for expected in range(cursor + 1, ready + 4):
                rows = await asyncio.gather(*(read(ws) for ws in sockets))
                assert all(n == expected for n, _ in rows), rows
                if expected > ready:
                    samples.extend(ms for _, ms in rows)
            print(
                f"{len(samples)} deliveries, 50 fans, max {max(samples):.1f} ms, p95 {sorted(samples)[142]:.1f} ms"
            )
            print(f"Raw min {min(samples):.1f} ms, estimated max latency range "
                  f"[{max(samples)-high:.1f}, {max(samples)-low:.1f}] ms")
        finally:
            await asyncio.gather(*(ws.close() for ws in sockets))
        await asyncio.sleep(5.2)
        end = await current()
        assert end >= expected + 1
        async with connect(expected) as ws:
            for n in range(expected + 1, end + 2):
                assert (await read(ws))[0] == n
        print(
            f"Replay {end-expected} missed deliveries plus next live ball in order OK"
        )
        assert low <= high, "Clock changed during calibration"
        assert 0 <= min(samples) and max(samples) < 1000, "Raw latency failed. Check clock sync and latency."
        assert max(samples) - low < 1000, "Cannot confirm sub-second delivery within clock uncertainty"


if __name__ == "__main__":
    asyncio.run(
        run(sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8000")
    )
