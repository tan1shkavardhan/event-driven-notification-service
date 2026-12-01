import json
import time
from uuid import uuid4

import pytest
import redis
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app
from app.core.config import settings
from app.delivery.realtime import CHANNEL


@pytest.fixture
def redis_client():
    client = redis.Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
    )

    yield client

    client.close()


def wait_for_subscriber(client, timeout=5):
    deadline = time.time() + timeout

    while time.time() < deadline:
        subscribers = client.pubsub_numsub(CHANNEL)

        if subscribers and subscribers[0][1] > 0:
            return

        time.sleep(0.1)

    raise AssertionError("Realtime subscriber did not start")


def test_valid_ticket_connects_and_is_consumed(redis_client):
    tenant_id = uuid4()
    user_id = uuid4()
    ticket = f"integration-{uuid4()}"

    ticket_key = f"ws_ticket:{ticket}"

    redis_client.set(
        ticket_key,
        json.dumps({
            "tenant_id": str(tenant_id),
            "user_id": str(user_id),
        }),
        ex=60,
    )

    with TestClient(app) as client:
        with client.websocket_connect(
            f"/api/v1/notifications/ws?ticket={ticket}"
        ) as websocket:
            assert redis_client.get(ticket_key) is None

            websocket.send_text("keepalive")

    assert redis_client.get(ticket_key) is None


def test_reused_ticket_is_rejected(redis_client):
    tenant_id = uuid4()
    user_id = uuid4()
    ticket = f"reuse-{uuid4()}"

    ticket_key = f"ws_ticket:{ticket}"

    redis_client.set(
        ticket_key,
        json.dumps({
            "tenant_id": str(tenant_id),
            "user_id": str(user_id),
        }),
        ex=60,
    )

    with TestClient(app) as client:
        with client.websocket_connect(
            f"/api/v1/notifications/ws?ticket={ticket}"
        ):
            pass

        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect(
                f"/api/v1/notifications/ws?ticket={ticket}"
            ):
                pass

        assert exc.value.code == 1008


def test_real_redis_expiry_rejects_ticket(redis_client):
    tenant_id = uuid4()
    user_id = uuid4()
    ticket = f"expiry-{uuid4()}"

    ticket_key = f"ws_ticket:{ticket}"

    redis_client.set(
        ticket_key,
        json.dumps({
            "tenant_id": str(tenant_id),
            "user_id": str(user_id),
        }),
        ex=1,
    )

    time.sleep(1.2)

    assert redis_client.get(ticket_key) is None

    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect(
                f"/api/v1/notifications/ws?ticket={ticket}"
            ):
                pass

        assert exc.value.code == 1008


def test_redis_pubsub_delivers_notification_to_websocket(
    redis_client,
):
    tenant_id = uuid4()
    user_id = uuid4()
    ticket = f"delivery-{uuid4()}"

    redis_client.set(
        f"ws_ticket:{ticket}",
        json.dumps({
            "tenant_id": str(tenant_id),
            "user_id": str(user_id),
        }),
        ex=60,
    )

    notification = {
        "id": str(uuid4()),
        "title": "Integration Test Notification",
        "body": "Delivered through Redis Pub/Sub",
        "channel": "IN_APP",
    }

    with TestClient(app) as client:
        wait_for_subscriber(redis_client)

        with client.websocket_connect(
            f"/api/v1/notifications/ws?ticket={ticket}"
        ) as websocket:

            redis_client.publish(
                CHANNEL,
                json.dumps({
                    "tenant_id": str(tenant_id),
                    "user_id": str(user_id),
                    "notification": notification,
                }),
            )

            received = websocket.receive_json()

            assert received == notification