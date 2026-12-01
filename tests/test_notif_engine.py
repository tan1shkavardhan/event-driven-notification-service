import pytest

from sqlalchemy import select, func

from app.models.user import User
from app.models.notif_template import NotificationTemplate
from app.models.notif_preference import NotificationPreference
from app.models.notification import Notification
from app.services.notif_engine import (
    process_notification_event,
    render_template,
)


async def create_template(
    db_session,
    tenant_id,
    event_type="test.notification",
    title="Notification for {message}",
    body="Hello {name}",
    channel="IN_APP",
):
    template = NotificationTemplate(
        tenant_id=tenant_id,
        event_type=event_type,
        title_template=title,
        body_template=body,
        channel=channel,
        is_active=True,
    )

    db_session.add(template)
    await db_session.flush()

    return template


async def notification_count(db_session, event_id):
    result = await db_session.execute(
        select(func.count())
        .select_from(Notification)
        .where(Notification.event_id == event_id)
    )
    return result.scalar_one()


@pytest.mark.asyncio
async def test_notification_generation_success(
    db_session,
    test_tenant,
    test_user,
    test_event,
):
    test_event.payload = {
        "recipient_ids": ["test-user-101"],
        "message": "Assignment Published",
        "name": "Student",
    }

    await create_template(db_session, test_tenant["tenant"].id)

    result = await process_notification_event(db_session, test_event)

    assert result == {
        "recipients": 1,
        "created": 1,
        "skipped_by_preference": 0,
    }

    assert await notification_count(db_session, test_event.id) == 1

    notification = (
        await db_session.execute(
            select(Notification).where(
                Notification.event_id == test_event.id
            )
        )
    ).scalars().first()

    assert notification.title == "Notification for Assignment Published"
    assert notification.body == "Hello Student"
    assert notification.channel == "IN_APP"
    assert notification.is_read is False


@pytest.mark.asyncio
async def test_notification_generation_multiple_recipients(
    db_session,
    test_tenant,
    test_user,
    test_event,
):
    second_user = User(
        tenant_id=test_tenant["tenant"].id,
        external_user_id="test-user-102",
        email="student102@example.com",
        full_name="Student Two",
        is_active=True,
    )

    db_session.add(second_user)
    await db_session.flush()

    test_event.payload = {
        "recipient_ids": ["test-user-101", "test-user-102"],
        "message": "New Assignment",
        "name": "Student",
    }

    await create_template(db_session, test_tenant["tenant"].id)

    result = await process_notification_event(db_session, test_event)

    assert result["recipients"] == 2
    assert result["created"] == 2
    assert result["skipped_by_preference"] == 0
    assert await notification_count(db_session, test_event.id) == 2


@pytest.mark.asyncio
async def test_disabled_preference_skips_notification(
    db_session,
    test_tenant,
    test_user,
    test_event,
):
    preference = NotificationPreference(
        tenant_id=test_tenant["tenant"].id,
        user_id=test_user.id,
        channel="IN_APP",
        is_enabled=False,
    )

    db_session.add(preference)

    test_event.payload = {
        "recipient_ids": ["test-user-101"],
        "message": "Assignment",
        "name": "Student",
    }

    await create_template(db_session, test_tenant["tenant"].id)

    result = await process_notification_event(db_session, test_event)

    assert result["recipients"] == 1
    assert result["created"] == 0
    assert result["skipped_by_preference"] == 1
    assert await notification_count(db_session, test_event.id) == 0


@pytest.mark.asyncio
async def test_missing_preference_defaults_to_enabled(
    db_session,
    test_tenant,
    test_user,
    test_event,
):
    test_event.payload = {
        "recipient_ids": ["test-user-101"],
        "message": "Assignment",
        "name": "Student",
    }

    await create_template(db_session, test_tenant["tenant"].id)

    result = await process_notification_event(db_session, test_event)

    assert result["created"] == 1
    assert result["skipped_by_preference"] == 0


@pytest.mark.asyncio
async def test_duplicate_recipient_ids_are_deduplicated(
    db_session,
    test_tenant,
    test_user,
    test_event,
):
    test_event.payload = {
        "recipient_ids": [
            "test-user-101",
            "test-user-101",
            "test-user-101",
        ],
        "message": "Assignment",
        "name": "Student",
    }

    await create_template(db_session, test_tenant["tenant"].id)

    result = await process_notification_event(db_session, test_event)

    assert result["recipients"] == 1
    assert result["created"] == 1
    assert await notification_count(db_session, test_event.id) == 1


@pytest.mark.asyncio
async def test_reprocessing_event_does_not_create_duplicates(
    db_session,
    test_tenant,
    test_user,
    test_event,
):
    test_event.payload = {
        "recipient_ids": ["test-user-101"],
        "message": "Assignment",
        "name": "Student",
    }

    await create_template(db_session, test_tenant["tenant"].id)

    first_result = await process_notification_event(db_session, test_event)
    second_result = await process_notification_event(db_session, test_event)

    assert first_result["created"] == 1
    assert second_result["created"] == 0
    assert await notification_count(db_session, test_event.id) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "recipient_ids",
    [
        [],
        "test-user-101",
        [" "],
        [123],
        [None],
    ],
)
async def test_invalid_recipient_list_raises_error(
    db_session,
    test_event,
    recipient_ids,
):
    test_event.payload = {"recipient_ids": recipient_ids}

    with pytest.raises(ValueError):
        await process_notification_event(db_session, test_event)


@pytest.mark.asyncio
async def test_unknown_recipient_raises_error(
    db_session,
    test_event,
):
    test_event.payload = {"recipient_ids": ["unknown-user"]}

    with pytest.raises(ValueError, match="Recipients not found"):
        await process_notification_event(db_session, test_event)


@pytest.mark.asyncio
async def test_inactive_recipient_raises_error(
    db_session,
    test_user,
    test_event,
):
    test_user.is_active = False
    test_event.payload = {"recipient_ids": ["test-user-101"]}

    with pytest.raises(ValueError, match="Recipients not found"):
        await process_notification_event(db_session, test_event)


@pytest.mark.asyncio
async def test_missing_template_raises_error(
    db_session,
    test_user,
    test_event,
):
    test_event.payload = {"recipient_ids": ["test-user-101"]}

    with pytest.raises(ValueError, match="No active notification template"):
        await process_notification_event(db_session, test_event)


def test_unknown_template_placeholder_is_preserved():
    result = render_template(
        "Hello {name}, your {unknown_field} is ready",
        {"name": "Student"},
    )

    assert result == "Hello Student, your {unknown_field} is ready"


@pytest.mark.asyncio
async def test_empty_rendered_title_raises_error(
    db_session,
    test_tenant,
    test_user,
    test_event,
):
    test_event.payload = {
        "recipient_ids": ["test-user-101"],
        "title": "   ",
    }

    await create_template(
        db_session,
        test_tenant["tenant"].id,
        title="{title}",
    )

    with pytest.raises(ValueError, match="cannot be empty"):
        await process_notification_event(db_session, test_event)


@pytest.mark.asyncio
async def test_title_exceeding_255_characters_raises_error(
    db_session,
    test_tenant,
    test_user,
    test_event,
):
    test_event.payload = {
        "recipient_ids": ["test-user-101"],
        "title": "A" * 256,
    }

    await create_template(
        db_session,
        test_tenant["tenant"].id,
        title="{title}",
    )

    with pytest.raises(ValueError, match="exceeds 255"):
        await process_notification_event(db_session, test_event)