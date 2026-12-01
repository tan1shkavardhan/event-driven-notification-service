import asyncio
import uuid

import pytest

from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

from app.db.session import engine
from app.models.tenant import Tenant
from app.models.event import Event
from app.models.outbox import EventOutbox

import app.workers.outbox_worker as outbox_worker


class SynchronizedRedis:

    def __init__(self):
        self.calls = []
        self.both_workers_ready = asyncio.Event()

    async def xadd(self, stream_name, message):

        self.calls.append({
            "stream_name": stream_name,
            "message": message
        })

        if len(self.calls) >= 2:
            self.both_workers_ready.set()

        await asyncio.wait_for(
            self.both_workers_ready.wait(),
            timeout=5
        )

        return f"mock-stream-id-{len(self.calls)}"


@pytest.mark.asyncio
async def test_two_workers_claim_different_outbox_records(monkeypatch):

    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False
    )

    redis = SynchronizedRedis()

    monkeypatch.setattr(
        outbox_worker,
        "AsyncSessionLocal",
        session_factory
    )

    monkeypatch.setattr(
        outbox_worker,
        "get_redis",
        lambda: redis
    )

    monkeypatch.setattr(
        outbox_worker,
        "BATCH_SIZE",
        1
    )

    tenant_id = uuid.uuid4()
    event_ids = []

    try:

        async with session_factory() as db:

            tenant = Tenant(
                id=tenant_id,
                name="Concurrency Test Tenant",
                slug=f"concurrency-{tenant_id.hex}",
                api_key_hash="test-hash",
                is_active=True
            )

            db.add(tenant)
            await db.flush()

            for index in range(2):

                event = Event(
                    tenant_id=tenant_id,
                    event_id=f"concurrency-event-{index}",
                    event_type="concurrency.test",
                    payload={"index": index}
                )

                db.add(event)
                await db.flush()

                event_ids.append(event.id)

                outbox_entry = EventOutbox(
                    tenant_id=tenant_id,
                    event_id=event.id,
                    stream_name="notification_events",
                    message={
                        "tenant_id": str(tenant_id),
                        "event_id": str(event.id)
                    },
                    status="PENDING"
                )

                db.add(outbox_entry)

            await db.commit()

        await asyncio.wait_for(
            asyncio.gather(
                outbox_worker.publish_pending_events(),
                outbox_worker.publish_pending_events()
            ),
            timeout=10
        )

        published_event_ids = [
            call["message"]["event_id"]
            for call in redis.calls
        ]

        assert len(published_event_ids) == 2

        assert len(set(published_event_ids)) == 2

        async with session_factory() as db:

            result = await db.execute(
                select(EventOutbox).where(
                    EventOutbox.tenant_id == tenant_id
                )
            )

            entries = result.scalars().all()

            assert len(entries) == 2

            assert all(
                entry.status == "PUBLISHED"
                for entry in entries
            )

        print("Concurrent outbox publishing test passed.")

    finally:

        async with session_factory() as db:

            await db.execute(
                delete(EventOutbox).where(
                    EventOutbox.tenant_id == tenant_id
                )
            )

            await db.execute(
                delete(Event).where(
                    Event.tenant_id == tenant_id
                )
            )

            await db.execute(
                delete(Tenant).where(
                    Tenant.id == tenant_id
                )
            )

            await db.commit()

        await engine.dispose()