
import asyncio
import logging
from datetime import datetime, timezone

from redis.exceptions import RedisError
from sqlalchemy import select

from app.core.redis import close_redis, connect_redis, get_redis
from app.db.session import AsyncSessionLocal, engine
from app.models.outbox import EventOutbox

logger = logging.getLogger(__name__)

POLL_INTERVAL = 2

BATCH_SIZE = 1

async def publish_pending_events():
    redis = get_redis()

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(EventOutbox)
            .where(EventOutbox.status == "PENDING")
            .order_by(EventOutbox.created_at, EventOutbox.id)
            .limit(BATCH_SIZE)
            .with_for_update(skip_locked=True)
        )

        entries = result.scalars().all()

        if not entries:
            return 0

        entry = entries[0]

        try:
            stream_id = await redis.xadd(
                entry.stream_name,
                entry.message,
            )

            entry.attempts += 1
            entry.status = "PUBLISHED"
            entry.published_at = datetime.now(timezone.utc)
            entry.last_error = None

            await db.commit()

            logger.info(
                "Published outbox entry %s as Redis message %s",
                entry.id,
                stream_id,
            )

            return 1

        except RedisError as exc:
            await db.rollback()

            async with AsyncSessionLocal() as error_db:
                failed_entry = await error_db.get(
                    EventOutbox,
                    entry.id,
                )

                if failed_entry is not None:
                    failed_entry.attempts += 1
                    failed_entry.last_error = str(exc)[:2000]
                    await error_db.commit()

            logger.exception(
                "Redis publish failed for outbox entry %s",
                entry.id,
            )

            return 0

        except Exception:
            await db.rollback()
            raise


async def run_worker():
    logger.info("Outbox publisher worker started")

    while True:
        try:
            await publish_pending_events()

        except asyncio.CancelledError:
            raise

        except Exception:
            logger.exception("Outbox worker iteration failed")

        await asyncio.sleep(POLL_INTERVAL)


async def main():
    try:
        await connect_redis()
        await run_worker()

    except KeyboardInterrupt:
        logger.info("Outbox publisher worker stopped")

    finally:
        await close_redis()
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())