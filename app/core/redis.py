import logging

from redis.asyncio import Redis, from_url

from app.core.config import settings

logger = logging.getLogger(__name__)
redis_client: Redis | None = None


async def connect_redis() -> None:
    global redis_client

    if redis_client is not None:
        await redis_client.ping()
        return

    client = from_url(
        settings.REDIS_URL,
        decode_responses=True,
        health_check_interval=30,
        socket_connect_timeout=5,
        socket_timeout=5,
        retry_on_timeout=True,
    )

    try:
        await client.ping()
    except Exception:
        await client.aclose()
        raise

    redis_client = client
    logger.info("Redis connection established")


async def close_redis() -> None:
    global redis_client

    client = redis_client
    redis_client = None

    if client is not None:
        await client.aclose()
        logger.info("Redis connection closed")


def get_redis() -> Redis:
    if redis_client is None:
        raise RuntimeError("Redis is not connected")

    return redis_client
