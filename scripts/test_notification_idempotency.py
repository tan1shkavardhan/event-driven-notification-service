import asyncio

from sqlalchemy import select, func

from app.db.session import AsyncSessionLocal
from app.models.event import Event
from app.models.notification import Notification
from app.services.notif_engine import process_notification_event


async def main():
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Event).where(
                Event.event_id == "phase7_assignment_001"
            )
        )
        event = result.scalar_one()

        before = await db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.event_id == event.id)
        )

        print(f"Notifications before replay: {before}")

        result = await process_notification_event(db, event)
        await db.commit()

        after = await db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.event_id == event.id)
        )

        print(f"Notifications after replay: {after}")
        print(f"Replay result: {result}")

        assert before == 2
        assert after == 2

        print("IDEMPOTENCY TEST PASSED")


if __name__ == "__main__":
    asyncio.run(main())