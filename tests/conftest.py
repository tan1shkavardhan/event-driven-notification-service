import pytest
import pytest_asyncio

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import app
from app.db.session import engine, get_db
from app.models.tenant import Tenant
from app.models.user import User
from app.models.event import Event
from app.models.notification import Notification
from app.core.security import generate_api_key, hash_api_key


# DATABASE FIXTURE

@pytest_asyncio.fixture
async def db_session():
    """
    Create a test session inside an outer transaction.

    API commits use savepoints, allowing all test changes
    to be rolled back after each test.
    """

    # Prevent pooled async connections from crossing event loops.
    await engine.dispose()

    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()

            session = AsyncSession(
                bind=connection,
                expire_on_commit=False,
                join_transaction_mode="create_savepoint",
            )

            try:
                yield session

            finally:
                await session.close()

                if transaction.is_active:
                    await transaction.rollback()

    finally:
        # Close connections before the test event loop shuts down.
        await engine.dispose()



# TENANT FIXTURES

@pytest_asyncio.fixture
async def test_tenant(db_session):
    api_key = generate_api_key("test-tenant")

    tenant = Tenant(
        name="Test Tenant",
        slug="test-tenant",
        api_key_hash=hash_api_key(api_key),
        is_active=True,
    )

    db_session.add(tenant)
    await db_session.flush()

    return {
        "tenant": tenant,
        "api_key": api_key,
    }


@pytest_asyncio.fixture
async def second_tenant(db_session):
    api_key = generate_api_key("second-tenant")

    tenant = Tenant(
        name="Second Tenant",
        slug="second-tenant",
        api_key_hash=hash_api_key(api_key),
        is_active=True,
    )

    db_session.add(tenant)
    await db_session.flush()

    return {
        "tenant": tenant,
        "api_key": api_key,
    }



# USER FIXTURES

@pytest_asyncio.fixture
async def test_user(db_session, test_tenant):
    user = User(
        tenant_id=test_tenant["tenant"].id,
        external_user_id="test-user-101",
        email="test@example.com",
        full_name="Test User",
        is_active=True,
    )

    db_session.add(user)
    await db_session.flush()

    return user


@pytest_asyncio.fixture
async def second_tenant_user(db_session, second_tenant):
    user = User(
        tenant_id=second_tenant["tenant"].id,
        external_user_id="test-user-101",
        email="second@example.com",
        full_name="Second Tenant User",
        is_active=True,
    )

    db_session.add(user)
    await db_session.flush()

    return user



# EVENT FIXTURE

@pytest_asyncio.fixture
async def test_event(db_session, test_tenant):
    event = Event(
        tenant_id=test_tenant["tenant"].id,
        event_id="test-event-001",
        event_type="test.notification",
        payload={"message": "Test event"},
    )

    db_session.add(event)
    await db_session.flush()

    return event



# NOTIFICATION FIXTURE

@pytest_asyncio.fixture
async def test_notification(
    db_session,
    test_tenant,
    test_user,
    test_event,
):
    notification = Notification(
        tenant_id=test_tenant["tenant"].id,
        user_id=test_user.id,
        event_id=test_event.id,
        title="Test Notification",
        body="This is a test notification.",
        channel="IN_APP",
        status="PENDING",
        is_read=False,
    )

    db_session.add(notification)
    await db_session.flush()

    return notification



# API CLIENT FIXTURE


@pytest_asyncio.fixture
async def api_client(db_session):
    """
    Provide an HTTPX client using the test database session.
    """

    async def override_get_db():
        yield db_session

    # Preserve any override that existed before this fixture.
    previous_override = app.dependency_overrides.get(get_db)

    app.dependency_overrides[get_db] = override_get_db

    try:
        transport = ASGITransport(app=app)

        async with AsyncClient(
            transport=transport,
            base_url="http://test",
        ) as client:
            yield client

    finally:
        # Restore only the dependency changed by this fixture.
        if previous_override is not None:
            app.dependency_overrides[get_db] = previous_override
        else:
            app.dependency_overrides.pop(get_db, None)