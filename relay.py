"""Optional sender. The primary never waits for Redis to deliver a ball."""
import asyncio
import json
import logging
import os

CHANNEL = "krikbuzz:demo:v1"


async def publish(queue):
    from redis.asyncio import Redis
    from redis.exceptions import RedisError

    async with Redis.from_url(os.environ["KRIK_REDIS_URL"], socket_connect_timeout=2,
                              socket_timeout=2) as redis:
        while True:
            event = await queue.get()
            try:
                await redis.publish(CHANNEL, json.dumps(event))
            except (RedisError, OSError):
                logging.warning("Redis publish failed; secondary recovers balls from SQL")
                await asyncio.sleep(1)
