import pytest

from app.models.notification import Notification
from app.models.notif_preference import NotificationPreference


def notification_headers(test_tenant):
    return {
        "X-API-Key": test_tenant["api_key"],
        "X-External-User-ID": "test-user-101",
    }


@pytest.mark.asyncio
async def test_get_notifications(
    api_client,
    test_tenant,
    test_notification,
):
    response = await api_client.get(
        "/api/v1/notifications",
        headers=notification_headers(test_tenant),
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 1
    assert len(data["notifications"]) == 1
    assert data["notifications"][0]["title"] == "Test Notification"


@pytest.mark.asyncio
async def test_get_unread_count(
    api_client,
    test_tenant,
    test_notification,
):
    response = await api_client.get(
        "/api/v1/notifications/unread-count",
        headers=notification_headers(test_tenant),
    )

    assert response.status_code == 200
    assert response.json()["unread_count"] == 1


@pytest.mark.asyncio
async def test_mark_notification_as_read(
    api_client,
    test_tenant,
    test_notification,
):
    response = await api_client.patch(
        f"/api/v1/notifications/{test_notification.id}/read",
        headers=notification_headers(test_tenant),
    )

    assert response.status_code == 200
    assert response.json()["is_read"] is True


@pytest.mark.asyncio
async def test_mark_all_notifications_as_read(
    api_client,
    test_tenant,
    test_notification,
):
    response = await api_client.patch(
        "/api/v1/notifications/read-all",
        headers=notification_headers(test_tenant),
    )

    assert response.status_code == 200
    assert response.json()["updated_count"] == 1


@pytest.mark.asyncio
async def test_get_notification_preferences(
    api_client,
    test_tenant,
    test_user,
):
    response = await api_client.get(
        "/api/v1/notifications/preferences",
        headers=notification_headers(test_tenant),
    )

    assert response.status_code == 200

    preferences = response.json()["preferences"]

    assert len(preferences) == 2

    for preference in preferences:
        assert preference["is_enabled"] is True


@pytest.mark.asyncio
async def test_update_notification_preference(
    api_client,
    test_tenant,
    test_user,
):
    response = await api_client.put(
        "/api/v1/notifications/preferences",
        headers=notification_headers(test_tenant),
        json={
            "channel": "IN_APP",
            "is_enabled": False,
        },
    )

    assert response.status_code == 200
    assert response.json()["channel"] == "IN_APP"
    assert response.json()["is_enabled"] is False


@pytest.mark.asyncio
async def test_notification_user_not_found(
    api_client,
    test_tenant,
):
    headers = {
        "X-API-Key": test_tenant["api_key"],
        "X-External-User-ID": "unknown-user",
    }

    response = await api_client.get(
        "/api/v1/notifications",
        headers=headers,
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_notification_cannot_be_accessed_by_other_tenant(
    api_client,
    test_tenant,
    second_tenant,
    test_notification,
):
    headers = {
        "X-API-Key": second_tenant["api_key"],
        "X-External-User-ID": "test-user-101",
    }

    response = await api_client.patch(
        f"/api/v1/notifications/{test_notification.id}/read",
        headers=headers,
    )

    assert response.status_code == 404