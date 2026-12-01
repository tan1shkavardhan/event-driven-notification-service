import json

import pytest
from sqlalchemy import select

from app.models.notification import Notification
from app.models.notif_preference import NotificationPreference
from app.models.event import Event


@pytest.mark.asyncio
async def test_notification_list_is_tenant_isolated(
    api_client,
    test_tenant,
    second_tenant,
    second_tenant_user,
    test_notification,
):
    response = await api_client.get(
        "/api/v1/notifications",
        headers={
            "X-API-Key": second_tenant["api_key"],
            "X-External-User-ID": "test-user-101",
        },
    )

    assert response.status_code == 200
    assert response.json()["total"] == 0
    assert response.json()["notifications"] == []


@pytest.mark.asyncio
async def test_unread_count_is_tenant_isolated(
    api_client,
    second_tenant,
    second_tenant_user,
    test_notification,
):
    response = await api_client.get(
        "/api/v1/notifications/unread-count",
        headers={
            "X-API-Key": second_tenant["api_key"],
            "X-External-User-ID": "test-user-101",
        },
    )

    assert response.status_code == 200
    assert response.json()["unread_count"] == 0


@pytest.mark.asyncio
async def test_read_all_cannot_modify_other_tenant_notifications(
    api_client,
    db_session,
    test_tenant,
    second_tenant,
    second_tenant_user,
    test_notification,
):
    response = await api_client.patch(
        "/api/v1/notifications/read-all",
        headers={
            "X-API-Key": second_tenant["api_key"],
            "X-External-User-ID": "test-user-101",
        },
    )

    assert response.status_code == 200
    assert response.json()["updated_count"] == 0

    await db_session.refresh(test_notification)
    assert test_notification.is_read is False


@pytest.mark.asyncio
async def test_preferences_are_tenant_isolated(
    api_client,
    db_session,
    test_tenant,
    test_user,
    second_tenant,
    second_tenant_user,
):
    response = await api_client.put(
        "/api/v1/notifications/preferences",
        headers={
            "X-API-Key": second_tenant["api_key"],
            "X-External-User-ID": "test-user-101",
        },
        json={
            "channel": "IN_APP",
            "is_enabled": False,
        },
    )

    assert response.status_code == 200
    assert response.json()["is_enabled"] is False

    result = await db_session.execute(
        select(NotificationPreference).where(
            NotificationPreference.tenant_id == test_tenant["tenant"].id,
            NotificationPreference.user_id == test_user.id,
            NotificationPreference.channel == "IN_APP",
        )
    )

    assert result.scalar_one_or_none() is None

    result = await db_session.execute(
        select(NotificationPreference).where(
            NotificationPreference.tenant_id == second_tenant["tenant"].id,
            NotificationPreference.user_id == second_tenant_user.id,
            NotificationPreference.channel == "IN_APP",
        )
    )

    preference = result.scalar_one()
    assert preference.is_enabled is False


@pytest.mark.asyncio
async def test_event_ids_are_unique_per_tenant(
    api_client,
    test_tenant,
    second_tenant,
):
    payload = {
        "event_id": "shared-event-id",
        "event_type": "test.notification",
        "payload": {"message": "Tenant isolation test"},
    }

    first_response = await api_client.post(
        "/api/v1/events",
        headers={"X-API-Key": test_tenant["api_key"]},
        json=payload,
    )

    second_response = await api_client.post(
        "/api/v1/events",
        headers={"X-API-Key": second_tenant["api_key"]},
        json=payload,
    )

    assert first_response.status_code == 202
    assert second_response.status_code == 202


@pytest.mark.asyncio
async def test_websocket_ticket_rejects_user_from_another_tenant(
    api_client,
    second_tenant,
):
    response = await api_client.post(
        "/api/v1/notifications/ws-ticket",
        headers={"X-API-Key": second_tenant["api_key"]},
        params={"external_user_id": "unknown-user"},
    )

    assert response.status_code == 404