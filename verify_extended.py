"""Read-only 50-fan run on a deployment you control. Use synchronized clocks."""

import asyncio
import json
import math
import sys
import time

import httpx
import websockets

FANS = 50
BALLS = 30


async def run(origin):
    url = origin.replace("http", "ws", 1) + "/ws?matchId=demo&since="
    async with httpx.AsyncClient(base_url=origin, timeout=60) as client:

        async def current():
            r = await client.get("/api/matches")
            r.raise_for_status()
            return r.json()["matches"][0]["score"]["seq"]

        async def clock():
            start = time.time() * 1000
            r = await client.get("/api/time")
            end = time.time() * 1000
            stamp = r.raise_for_status().json()["ms"]
            return start - stamp, end - stamp

        cursor = await current()
        bounds = [await clock() for _ in range(3)]
        cursor = await current()
        records = [{} for _ in range(FANS)]
        ready = [asyncio.Event() for _ in records]
        finish = None

        async def fan(i):
            async with websockets.connect(
                url + str(cursor), open_timeout=40, ping_timeout=30
            ) as ws:
                ready[i].set()
                seq = cursor
                while finish is None or seq < finish:
                    raw = await asyncio.wait_for(ws.recv(), timeout=20)
                    received = time.time() * 1000
                    event = json.loads(raw)
                    if event["type"] != "ball":
                        continue
                    seq += 1
                    if event["seq"] != seq:
                        raise RuntimeError(
                            f"Fan {i} expected {seq}, got {event['seq']}"
                        )
                    records[i][seq] = (event["ts"], received - event["ts"])

        async with asyncio.TaskGroup() as group:
            for i in range(FANS):
                group.create_task(fan(i))
            await asyncio.gather(*(e.wait() for e in ready))
            # Readers timestamp immediately, even while this HTTP request is in flight.
            start = await current()
            finish = start + BALLS
            print(
                f"All {FANS} sockets open. Measuring {start + 1}..{finish}", flush=True
            )

        samples = []
        timestamps = []
        for n in range(start + 1, finish + 1):
            stamps = {r[n][0] for r in records}
            if len(stamps) != 1:
                raise RuntimeError(f"Different timestamps at {n}")
            timestamps.append(stamps.pop())
            samples.extend(r[n][1] for r in records)
        samples.sort()
        bounds.extend([await clock() for _ in range(2)])
        low = max(a for a, b in bounds)
        high = min(b for a, b in bounds)
        gap = max(b - a for a, b in zip(timestamps, timestamps[1:]))
        print(f"{len(samples)} live receipts. Max ball interval {gap} ms")
        for q in (0.50, 0.95, 0.99, 1):
            print(
                f"p{q * 100:.0f} raw {samples[math.ceil(q * len(samples)) - 1]:.1f} ms"
            )
        print(
            f"Clock offset [{low:.1f}, {high:.1f}] ms, max latency bounds "
            f"[{samples[-1] - high:.1f}, {samples[-1] - low:.1f}] ms"
        )
        print("Raw receipts >= 1000 ms:", sum(x >= 1000 for x in samples))
        await asyncio.sleep(6)
        end = await current()
        if end <= finish:
            raise RuntimeError("No new deliveries during disconnect")
        async with websockets.connect(url + str(finish)) as ws:
            for n in range(finish + 1, end + 2):
                while True:
                    event = json.loads(await asyncio.wait_for(ws.recv(), 15))
                    if event["type"] == "ball":
                        break
                if event["seq"] != n:
                    raise RuntimeError(f"Expected replay sequence {n}")
        print(f"Ordered catch-up through {end} plus {end + 1} OK")
        if (
            low > high
            or samples[0] < 0
            or samples[-1] >= 1000
            or samples[-1] - low >= 1000
        ):
            raise RuntimeError(
                "Sub-second delivery unconfirmed. Check clocks and network."
            )
        if gap > 3000:
            raise RuntimeError("Simulator interval exceeded three seconds")


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(run(sys.argv[1].rstrip("/")), 240))
