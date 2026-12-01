import pytest
from sqlalchemy.exc import IntegrityError

from app.db.session import AsyncSessionLocal
from app.models import Tenant, User, Event, Notification

import pytest
import pytest_asyncio

from app.db.session import AsyncSessionLocal, engine

@pytest_asyncio.fixture(autouse=True)
async def dispose_db_engine():
    yield
    await engine.dispose()

async def create_test_records(session):
    """Create two tenants, their users, and their events."""

    tenant_a = Tenant(
        name="Test Tenant A",
        slug="test-tenant-a",
        api_key_hash="test_hash_a"
    )

    tenant_b = Tenant(
        name="Test Tenant B",
        slug="test-tenant-b",
        api_key_hash="test_hash_b"
    )

    session.add_all([tenant_a, tenant_b])
    await session.flush()

    user_a = User(
        tenant_id=tenant_a.id,
        external_user_id="user_a"
    )

    user_b = User(
        tenant_id=tenant_b.id,
        external_user_id="user_b"
    )

    event_a = Event(
        tenant_id=tenant_a.id,
        event_id="event_a",
        event_type="test.event",
        payload={"message": "Tenant A event"}
    )

    event_b = Event(
        tenant_id=tenant_b.id,
        event_id="event_b",
        event_type="test.event",
        payload={"message": "Tenant B event"}
    )

    session.add_all([user_a, user_b, event_a, event_b])
    await session.flush()

    return tenant_a, tenant_b, user_a, user_b, event_a, event_b


@pytest.mark.asyncio
async def test_valid_same_tenant_notification():
    async with AsyncSessionLocal() as session:
        await session.begin()

        try:
            tenant_a, _, user_a, _, event_a, _ = (
                await create_test_records(session)
            )

            notification = Notification(
                tenant_id=tenant_a.id,
                user_id=user_a.id,
                event_id=event_a.id,
                title="Test notification",
                body="Valid same-tenant notification"
            )

            session.add(notification)
            await session.flush()

            assert notification.id is not None

        finally:
            await session.rollback()


@pytest.mark.asyncio
async def test_cross_tenant_user_reference_rejected():
    async with AsyncSessionLocal() as session:
        await session.begin()

        try:
            tenant_a, _, _, user_b, event_a, _ = (
                await create_test_records(session)
            )

            notification = Notification(
                tenant_id=tenant_a.id,
                user_id=user_b.id,  # Belongs to Tenant B
                event_id=event_a.id,
                title="Invalid notification",
                body="Cross-tenant user reference"
            )

            session.add(notification)

            with pytest.raises(IntegrityError):
                await session.flush()

        finally:
            await session.rollback()


@pytest.mark.asyncio
async def test_cross_tenant_event_reference_rejected():
    async with AsyncSessionLocal() as session:
        await session.begin()

        try:
            tenant_a, _, user_a, _, _, event_b = (
                await create_test_records(session)
            )

            notification = Notification(
                tenant_id=tenant_a.id,
                user_id=user_a.id,
                event_id=event_b.id,  # Belongs to Tenant B
                title="Invalid notification",
                body="Cross-tenant event reference"
            )

            session.add(notification)

            with pytest.raises(IntegrityError):
                await session.flush()

        finally:
            await session.rollback()