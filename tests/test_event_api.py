import pytest

from sqlalchemy import select, func

from app.models.event import Event
from app.models.outbox import EventOutbox


@pytest.mark.asyncio
async def test_event_ingestion_success(
    api_client,
    db_session,
    test_tenant,
):
    response = await api_client.post(
        "/api/v1/events",
        headers={
            "X-API-Key": test_tenant["api_key"],
        },
        json={
            "event_id": "event-success-001",
            "event_type": "assignment.published",
            "payload": {
                "recipient_ids": ["student-101"],
                "assignment_title": "Python Assignment",
            },
        },
    )

    assert response.status_code == 202

    data = response.json()

    assert data["event_id"] == "event-success-001"
    assert data["event_type"] == "assignment.published"
    assert data["status"] == "RECEIVED"


@pytest.mark.asyncio
async def test_event_ingestion_missing_api_key(api_client):
    response = await api_client.post(
        "/api/v1/events",
        json={
            "event_id": "event-unauthorized",
            "event_type": "test.event",
            "payload": {},
        },
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_event_ingestion_invalid_api_key(api_client):
    response = await api_client.post(
        "/api/v1/events",
        headers={
            "X-API-Key": "invalid-key",
        },
        json={
            "event_id": "event-invalid-key",
            "event_type": "test.event",
            "payload": {},
        },
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_event_ingestion_duplicate_event(
    api_client,
    test_tenant,
):
    headers = {
        "X-API-Key": test_tenant["api_key"],
    }

    payload = {
        "event_id": "duplicate-event-001",
        "event_type": "test.event",
        "payload": {"message": "Duplicate test"},
    }

    first_response = await api_client.post(
        "/api/v1/events",
        headers=headers,
        json=payload,
    )

    second_response = await api_client.post(
        "/api/v1/events",
        headers=headers,
        json=payload,
    )

    assert first_response.status_code == 202
    assert second_response.status_code == 409


@pytest.mark.asyncio
async def test_event_ingestion_invalid_event_type(
    api_client,
    test_tenant,
):
    response = await api_client.post(
        "/api/v1/events",
        headers={
            "X-API-Key": test_tenant["api_key"],
        },
        json={
            "event_id": "invalid-event-type",
            "event_type": "invalid event type!",
            "payload": {},
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_event_ingestion_missing_payload(
    api_client,
    test_tenant,
):
    response = await api_client.post(
        "/api/v1/events",
        headers={
            "X-API-Key": test_tenant["api_key"],
        },
        json={
            "event_id": "missing-payload",
            "event_type": "test.event",
        },
    )

    assert response.status_code == 422