import asyncio
import json
import logging
import socket
from datetime import datetime, timezone
from uuid import UUID

from redis.exceptions import ResponseError
from sqlalchemy import select

from app.core.config import settings
from app.core.redis import connect_redis, close_redis, get_redis
from app.db.session import AsyncSessionLocal, engine
from app.models.event import Event
from app.services.notif_engine import process_notification_event
from app.models.notification import Notification

CONSUMER_GROUP = "notification_workers"
CONSUMER_NAME = f"worker_{socket.gethostname()}"

DLQ_STREAM = f"{settings.REDIS_STREAM_KEY}:dead_letter"

MAX_ATTEMPTS = 3
CLAIM_IDLE_TIME = 10000
BATCH_SIZE = 5
POLL_ERROR_DELAY = 2

logger = logging.getLogger(__name__)


async def create_consumer_group():
    redis = get_redis()

    try:
        await redis.xgroup_create(
            name=settings.REDIS_STREAM_KEY,
            groupname=CONSUMER_GROUP,
            id="0",
            mkstream=True,
        )
        print(f"Created consumer group: {CONSUMER_GROUP}")

    except ResponseError as exc:
        if "BUSYGROUP" in str(exc):
            print(f"Using existing consumer group: {CONSUMER_GROUP}")
        else:
            raise


async def acknowledge_message(message_id: str):
    redis = get_redis()

    await redis.xack(
        settings.REDIS_STREAM_KEY,
        CONSUMER_GROUP,
        message_id,
    )

    print(f"ACK: {message_id}")


async def get_delivery_count(message_id: str) -> int:
    redis = get_redis()

    pending = await redis.xpending_range(
        settings.REDIS_STREAM_KEY,
        CONSUMER_GROUP,
        min=message_id,
        max=message_id,
        count=1,
    )

    if not pending:
        return 1

    return pending[0]["times_delivered"]


async def move_to_dlq(
    message_id: str,
    data: dict,
    attempts: int,
    error: str,
):
    redis = get_redis()

    dlq_data = {
        "original_message_id": message_id,
        "original_stream": settings.REDIS_STREAM_KEY,
        "attempts": str(attempts),
        "failure_reason": str(error)[:2000],
        "failed_at": datetime.now(timezone.utc).isoformat(),
        "original_data": json.dumps(data),
    }

    # Write to DLQ before acknowledging the original message.
    await redis.xadd(DLQ_STREAM, dlq_data)
    await acknowledge_message(message_id)

    print(f"Moved to Dead-Letter Queue: {message_id}")


async def process_event(data: dict):
    event_uuid = data.get("event_uuid")
    tenant_id = data.get("tenant_id")

    if not event_uuid or not tenant_id:
        raise ValueError("Missing event_uuid or tenant_id")

    try:
        event_uuid = UUID(event_uuid)
        tenant_id = UUID(tenant_id)
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid event or tenant UUID") from exc

    async with AsyncSessionLocal() as db:
        try:
            # Lock the event row so two consumers cannot process it
            # concurrently.
            result = await db.execute(
                select(Event)
                .where(
                    Event.id == event_uuid,
                    Event.tenant_id == tenant_id,
                )
                .with_for_update()
            )

            event = result.scalar_one_or_none()

            if event is None:
                raise ValueError(
                    f"Event not found: {event_uuid}"
                )

            if event.status == "PROCESSED":
                print(f"Already processed: {event.event_id}")
                await db.rollback()
                return

            print(f"\nProcessing event: {event.event_id}")
            print(f"Type: {event.event_type}")

            event.status = "PROCESSING"

            # Create notifications in the same PostgreSQL transaction.
            result = await process_notification_event(db, event)

            event.status = "PROCESSED"
            event.processed_at = datetime.now(timezone.utc)

            # Notifications and event status commit together.
            await db.commit()

            # PostgreSQL is authoritative. Redis Pub/Sub is best-effort;
            # a Pub/Sub outage must not cause an already-committed event
            # to be retried and then ACKed without another publish attempt.
            try:
                await publish_realtime_notifications(
                    tenant_id=tenant_id,
                    event_id=event_uuid,
                )
            except Exception:
                logger.exception(
                    "Realtime publish failed for processed event %s; "
                    "notifications remain available through the REST API",
                    event.event_id,
                )

            print(
                f"Processed: {event.event_id} | "
                f"Recipients: {result['recipients']} | "
                f"Created: {result['created']} | "
                f"Preference skips: {result['skipped_by_preference']}"
            )

        except Exception:
            await db.rollback()
            raise


async def handle_message(message_id: str, data: dict):
    attempts = await get_delivery_count(message_id)

    print(f"\nMessage: {message_id}")
    print(f"Delivery attempt: {attempts}/{MAX_ATTEMPTS}")

    try:
        await process_event(data)

    except Exception as exc:
        print(f"Processing failed: {exc}")

        if attempts >= MAX_ATTEMPTS:
            await move_to_dlq(
                message_id,
                data,
                attempts,
                str(exc),
            )
        else:
            print(
                f"Message remains pending. "
                f"Retry after {CLAIM_IDLE_TIME} ms."
            )

        return

    await acknowledge_message(message_id)


async def recover_pending_messages():
    redis = get_redis()

    result = await redis.xautoclaim(
        name=settings.REDIS_STREAM_KEY,
        groupname=CONSUMER_GROUP,
        consumername=CONSUMER_NAME,
        min_idle_time=CLAIM_IDLE_TIME,
        start_id="0-0",
        count=BATCH_SIZE,
    )

    messages = result[1]

    for message_id, data in messages:
        try:
            print(f"\nRecovering pending message: {message_id}")
            await handle_message(message_id, data)

        except Exception as exc:
            print(f"Recovery error for {message_id}: {exc}")


async def consume_new_messages():
    redis = get_redis()

    messages = await redis.xreadgroup(
        groupname=CONSUMER_GROUP,
        consumername=CONSUMER_NAME,
        streams={
            settings.REDIS_STREAM_KEY: ">"
        },
        count=BATCH_SIZE,
        block=1000,
    )

    for stream_name, stream_messages in messages:
        for message_id, data in stream_messages:
            try:
                await handle_message(message_id, data)

            except Exception as exc:
                print(f"Worker error for {message_id}: {exc}")


async def run_worker():
    await create_consumer_group()

    print("\nNotification Event Worker started.")
    print(f"Consumer: {CONSUMER_NAME}")
    print(f"Stream: {settings.REDIS_STREAM_KEY}")
    print(f"DLQ: {DLQ_STREAM}")
    print(f"Maximum attempts: {MAX_ATTEMPTS}\n")

    while True:
        try:
            await recover_pending_messages()
            await consume_new_messages()
        except asyncio.CancelledError:
            raise
        except RedisError:
            logger.exception("Redis error in event worker loop; retrying")
            await asyncio.sleep(POLL_ERROR_DELAY)
        except Exception:
            logger.exception("Unexpected event worker loop error; retrying")
            await asyncio.sleep(POLL_ERROR_DELAY)


async def main():
    try:
        await connect_redis()
        await run_worker()

    except KeyboardInterrupt:
        print("\nWorker stopped.")

    finally:
        await close_redis()
        await engine.dispose()


async def publish_realtime_notifications(
    tenant_id,
    event_id,
):
    redis = get_redis()

    async with AsyncSessionLocal() as db:

        result = await db.execute(
            select(Notification).where(
                Notification.tenant_id == tenant_id,
                Notification.event_id == event_id,
                Notification.channel == "IN_APP",
            )
        )

        notifications = result.scalars().all()

        for notification in notifications:

            message = {
                "tenant_id": str(notification.tenant_id),
                "user_id": str(notification.user_id),
                "notification": {
                    "id": str(notification.id),
                    "event_id": str(notification.event_id),
                    "title": notification.title,
                    "body": notification.body,
                    "channel": notification.channel,
                    "status": notification.status,
                    "is_read": notification.is_read,
                    "created_at": notification.created_at.isoformat(),
                },
            }

            await redis.publish(
                "notification_realtime",
                json.dumps(message),
            )



if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())