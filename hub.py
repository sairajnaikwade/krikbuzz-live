"""Secondary socket process. Only server:app owns simulation and API writes."""
import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from redis.asyncio import Redis
from redis.exceptions import RedisError

import ball_store
import relay
import server


def accept_ball(ball):
    server.recent_events.append(ball)
    server.broadcast(ball)


def recover():
    # Fetch only the gap, including a missed last delivery during Redis downtime.
    cursor = server.recent_events[-1]["seq"]
    rows = server.db.execute(
        "SELECT event FROM balls WHERE seq>? ORDER BY seq LIMIT 256", (cursor,)
    )
    for row in rows:
        accept_ball(ball_store.event(row[0]))


def receive(event):
    if event["type"] == "ball":
        cursor = server.recent_events[-1]["seq"]
        if event["seq"] > cursor + 1:
            recover()
        if event["seq"] == server.recent_events[-1]["seq"] + 1:
            accept_ball(event)
        return
    if event["type"] == "commentary":
        for ball in reversed(server.recent_events):
            if ball["seq"] == event["seq"]:
                ball.update(commentary=event["commentary"], ai=True)
                break
    server.broadcast(event)


async def listen(redis, ready):
    while True:
        try:
            async with redis.pubsub() as sub:
                await sub.subscribe(relay.CHANNEL)
                # Wait for the subscription acknowledgement before sampling SQL.
                ack = await sub.get_message(timeout=5)
                if not ack or ack["type"] != "subscribe":
                    raise TimeoutError()
                if not server.recent_events:
                    row = server.one("SELECT event FROM balls ORDER BY seq DESC LIMIT 1")
                    if not row:
                        raise RuntimeError("Start server:app before the secondary hub")
                    server.recent_events.append(ball_store.event(row[0]))
                recover()
                ready.set()
                while True:
                    msg = await sub.get_message(timeout=2)
                    if msg and msg["type"] == "message":
                        receive(json.loads(msg["data"]))
                    if time.time() * 1000 - server.recent_events[-1]["ts"] > 3200:
                        recover()
        except (RedisError, OSError):
            logging.warning("Redis disconnected; retrying subscription")
            if server.recent_events:
                recover()
            await asyncio.sleep(1)


@asynccontextmanager
async def lifespan(app):
    url = os.environ["KRIK_REDIS_URL"]
    server.db = server.storage.connect()
    server.recent_events.clear()
    ready = asyncio.Event()
    try:
        async with Redis.from_url(url, socket_connect_timeout=2, socket_timeout=6) as redis:
            async with asyncio.TaskGroup() as group:
                listener = group.create_task(listen(redis, ready))
                await asyncio.wait_for(ready.wait(), 12)
                try:
                    yield
                finally:
                    listener.cancel()
    finally:
        server.db.close()


app = FastAPI(lifespan=lifespan)
app.websocket("/ws")(server.socket)


@app.get("/api/health")
async def health():
    if time.time() * 1000 - server.recent_events[-1]["ts"] > 12000:
        raise HTTPException(503, "Secondary feed stalled")
    return {"status": "ok"}
