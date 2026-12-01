import asyncio
from uuid import UUID

from sqlalchemy import select, func

from app.db.session import AsyncSessionLocal
from app.models.event import Event
from app.models.notification import Notification
from app.services.notif_engine import process_notification_event


TENANT_ID = UUID("950a8adf-4557-4f92-99bd-2db136a550fb")
EVENT_ID = "phase7_assignment_001"


async def get_notification_count():
    async with AsyncSessionLocal() as db:
        result = await db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(
                Notification.tenant_id == TENANT_ID,
                Notification.event_id.in_(
                    select(Event.id).where(
                        Event.tenant_id == TENANT_ID,
                        Event.event_id == EVENT_ID,
                    )
                ),
            )
        )
        return result or 0


async def run_failure_test(test_name, modify_event, expected_error):
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Event).where(
                Event.tenant_id == TENANT_ID,
                Event.event_id == EVENT_ID,
            )
        )
        event = result.scalar_one()

        before = await get_notification_count()

        modify_event(event)

        try:
            await process_notification_event(db, event)

        except ValueError as exc:
            await db.rollback()

            after = await get_notification_count()

            print(f"\n{test_name}")
            print(f"Expected failure: {exc}")

            assert expected_error in str(exc)
            assert before == after, (
                f"Notifications changed: before={before}, after={after}"
            )

            print(f"Notifications before: {before}")
            print(f"Notifications after:  {after}")
            print("PASSED: No partial notifications created.")

        else:
            await db.rollback()
            raise AssertionError(
                f"{test_name} should have failed but succeeded."
            )


async def main():
    await run_failure_test(
        test_name="TEST 1: Invalid recipient",
        modify_event=lambda event: setattr(
            event,
            "payload",
            {
                **event.payload,
                "recipient_ids": [
                    "student_101",
                    "nonexistent_user",
                ],
            },
        ),
        expected_error="Recipients not found or inactive",
    )

    await run_failure_test(
        test_name="TEST 2: Missing notification template",
        modify_event=lambda event: setattr(
            event,
            "event_type",
            "phase7.nonexistent_event",
        ),
        expected_error="No active notification template found",
    )

    print("\n===================================")
    print("PHASE 7 FAILURE-PATH TESTS PASSED")
    print("===================================")


if __name__ == "__main__":
    asyncio.run(main())