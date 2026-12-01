import asyncio
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

from app.db.session import engine
from app.models.tenant import Tenant
from app.models.event import Event
from app.models.outbox import EventOutbox
from app.models.user import User
from app.models.notif_template import NotificationTemplate
from app.models.notification import Notification
from app.schemas.event import EventCreate
from app.api.v1.events import ingest_event
from app.services.notif_engine import process_notification_event


@pytest.mark.asyncio
async def test_concurrent_event_ingestion_is_idempotent():

    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False
    )

    tenant_id = uuid.uuid4()

    try:
        async with session_factory() as db:
            tenant = Tenant(
                id=tenant_id,
                name="Event Concurrency Tenant",
                slug=f"event-concurrency-{tenant_id.hex}",
                api_key_hash="test-hash",
                is_active=True
            )

            db.add(tenant)
            await db.commit()

        async with session_factory() as db:
            tenant = await db.get(Tenant, tenant_id)

        event_data = EventCreate(
            event_id="concurrent-event-001",
            event_type="concurrency.test",
            payload={"message": "Concurrent test"}
        )

        async def submit_event():
            async with session_factory() as db:
                try:
                    await ingest_event(event_data, tenant, db)
                    return "created"
                except HTTPException as exc:
                    return exc.status_code

        results = await asyncio.gather(
            submit_event(),
            submit_event()
        )

        assert results.count("created") == 1
        assert results.count(409) == 1

        async with session_factory() as db:
            result = await db.execute(
                select(func.count())
                .select_from(Event)
                .where(
                    Event.tenant_id == tenant_id,
                    Event.event_id == "concurrent-event-001"
                )
            )

            assert result.scalar_one() == 1

        print("Concurrent event ingestion test passed.")

    finally:
        async with session_factory() as db:
            await db.execute(
                EventOutbox.__table__.delete().where(
                    EventOutbox.tenant_id == tenant_id
                )
            )

            await db.execute(
                Event.__table__.delete().where(
                    Event.tenant_id == tenant_id
                )
            )

            await db.execute(
                Tenant.__table__.delete().where(
                    Tenant.id == tenant_id
                )
            )

            await db.commit()

        await engine.dispose()


@pytest.mark.asyncio
async def test_concurrent_notification_processing_is_idempotent():

    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False
    )

    tenant_id = uuid.uuid4()
    event_id = uuid.uuid4()

    try:
        async with session_factory() as db:

            tenant = Tenant(
                id=tenant_id,
                name="Notification Concurrency Tenant",
                slug=f"notification-concurrency-{tenant_id.hex}",
                api_key_hash="test-hash",
                is_active=True
            )

            db.add(tenant)
            await db.flush()

            user = User(
                tenant_id=tenant_id,
                external_user_id="concurrent-user",
                email="concurrent@example.com",
                full_name="Concurrent User",
                is_active=True
            )

            db.add(user)

            event = Event(
                id=event_id,
                tenant_id=tenant_id,
                event_id="notification-concurrent-001",
                event_type="concurrency.notification",
                payload={
                    "recipient_ids": ["concurrent-user"],
                    "message": "Concurrent notification"
                }
            )

            db.add(event)

            template = NotificationTemplate(
                tenant_id=tenant_id,
                event_type="concurrency.notification",
                title_template="Notification: {message}",
                body_template="Hello {message}",
                channel="IN_APP",
                is_active=True
            )

            db.add(template)
            await db.commit()

        async def process_event():

            async with session_factory() as db:

                event = await db.get(Event, event_id)

                result = await process_notification_event(
                    db,
                    event
                )

                await db.commit()

                return result

        results = await asyncio.gather(
            process_event(),
            process_event()
        )

        async with session_factory() as db:

            count_result = await db.execute(
                select(func.count())
                .select_from(Notification)
                .where(
                    Notification.tenant_id == tenant_id,
                    Notification.event_id == event_id
                )
            )

            notification_count = count_result.scalar_one()

        assert sum(result["created"] for result in results) == 1
        assert notification_count == 1

        print("Concurrent notification processing test passed.")

    finally:
        async with session_factory() as db:
            await db.execute(
                Notification.__table__.delete().where(
                    Notification.tenant_id == tenant_id
                )
            )

            await db.execute(
                Event.__table__.delete().where(
                    Event.tenant_id == tenant_id
                )
            )

            await db.execute(
                User.__table__.delete().where(
                    User.tenant_id == tenant_id
                )
            )

            await db.execute(
                NotificationTemplate.__table__.delete().where(
                    NotificationTemplate.tenant_id == tenant_id
                )
            )

            await db.execute(
                Tenant.__table__.delete().where(
                    Tenant.id == tenant_id
                )
            )

            await db.commit()

        await engine.dispose()