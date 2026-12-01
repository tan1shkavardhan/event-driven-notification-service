import asyncio

from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models.event import Event
from app.services.stream_service import publish_event
from app.core.redis import connect_redis, close_redis


async def main():

    await connect_redis()

    try:
        async with AsyncSessionLocal() as db:

            result = await db.execute(
                select(Event)
                .order_by(Event.received_at.desc())
                .limit(1)
            )

            event = result.scalar_one_or_none()

            if event is None:
                print("No events found in PostgreSQL.")
                return

            stream_id = await publish_event(event)

            print("\nEvent published successfully!")
            print(f"Event ID: {event.event_id}")
            print(f"Event Type: {event.event_type}")
            print(f"Redis Stream ID: {stream_id}")

    finally:
        await close_redis()


if __name__ == "__main__":
    asyncio.run(main())