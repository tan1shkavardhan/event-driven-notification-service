import json

from redis.exceptions import RedisError

from app.core.config import settings
from app.core.redis import get_redis
from app.models.event import Event


async def publish_event(event: Event) -> str:
    """
    Publish a persisted event to the Redis Stream.

    Returns:
        Redis Stream message ID.
    """

    redis = get_redis()

    message = {
        "event_id": str(event.event_id),
        "event_uuid": str(event.id),
        "tenant_id": str(event.tenant_id),
        "event_type": event.event_type,
        "payload": json.dumps(event.payload),
    }

    try:
        stream_id = await redis.xadd(
            settings.REDIS_STREAM_KEY,
            message
        )

        return stream_id

    except RedisError as exc:
        raise RuntimeError(
            "Failed to publish event to Redis Stream"
        ) from exc