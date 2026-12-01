import asyncio
import json
import logging
from uuid import UUID

from redis.exceptions import RedisError

from app.core.redis import get_redis
from app.websocket.manager import manager

logger = logging.getLogger(__name__)
CHANNEL = "notification_realtime"
RECONNECT_DELAY = 2


async def realtime_subscriber():
    while True:
        pubsub = None

        try:
            redis = get_redis()
            pubsub = redis.pubsub()
            await pubsub.subscribe(CHANNEL)
            logger.info("Subscribed to Redis channel: %s", CHANNEL)

            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue

                try:
                    data = json.loads(message["data"])
                    tenant_id = UUID(data["tenant_id"])
                    user_id = UUID(data["user_id"])
                    notification = data["notification"]

                    connection_count = await manager.get_connection_count(
                        tenant_id,
                        user_id,
                    )
                    delivered = await manager.send_to_user(
                        tenant_id,
                        user_id,
                        notification,
                    )

                    logger.info(
                        "Realtime delivery tenant=%s user=%s delivered=%s/%s",
                        tenant_id,
                        user_id,
                        delivered,
                        connection_count,
                    )
                except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                    logger.exception("Ignoring malformed realtime message")
                except Exception:
                    logger.exception("Realtime WebSocket delivery failed")

        except asyncio.CancelledError:
            raise
        except (RedisError, RuntimeError):
            logger.exception("Realtime subscriber disconnected; reconnecting")
            await asyncio.sleep(RECONNECT_DELAY)
        except Exception:
            logger.exception("Unexpected realtime subscriber error; reconnecting")
            await asyncio.sleep(RECONNECT_DELAY)
        finally:
            if pubsub is not None:
                try:
                    await pubsub.unsubscribe(CHANNEL)
                except Exception:
                    logger.debug("Pub/Sub unsubscribe failed", exc_info=True)
                try:
                    await pubsub.aclose()
                except Exception:
                    logger.debug("Pub/Sub close failed", exc_info=True)
