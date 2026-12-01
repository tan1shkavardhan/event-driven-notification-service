import asyncio
from uuid import uuid4
from unittest.mock import AsyncMock
import json

import pytest
from fastapi import WebSocketDisconnect

from app.websocket.manager import ConnectionManager
import app.api.v1.websocket as websocket_routes


@pytest.mark.asyncio
async def test_multiple_connections_for_same_user():
    manager = ConnectionManager()

    tenant_id = uuid4()
    user_id = uuid4()

    websocket_1 = AsyncMock()
    websocket_2 = AsyncMock()

    await manager.connect(websocket_1, tenant_id, user_id)
    await manager.connect(websocket_2, tenant_id, user_id)

    count = await manager.get_connection_count(tenant_id, user_id)

    assert count == 2


@pytest.mark.asyncio
async def test_disconnect_removes_only_target_connection():
    manager = ConnectionManager()

    tenant_id = uuid4()
    user_id = uuid4()

    websocket_1 = AsyncMock()
    websocket_2 = AsyncMock()

    await manager.connect(websocket_1, tenant_id, user_id)
    await manager.connect(websocket_2, tenant_id, user_id)

    await manager.disconnect(websocket_1, tenant_id, user_id)

    count = await manager.get_connection_count(tenant_id, user_id)

    assert count == 1
    assert websocket_2 in manager.active_connections[(tenant_id, user_id)]


@pytest.mark.asyncio
async def test_disconnect_removes_empty_connection_group():
    manager = ConnectionManager()

    tenant_id = uuid4()
    user_id = uuid4()

    websocket = AsyncMock()

    await manager.connect(websocket, tenant_id, user_id)
    await manager.disconnect(websocket, tenant_id, user_id)

    assert await manager.get_connection_count(tenant_id, user_id) == 0
    assert (tenant_id, user_id) not in manager.active_connections


@pytest.mark.asyncio
async def test_message_is_delivered_to_all_user_connections():
    manager = ConnectionManager()

    tenant_id = uuid4()
    user_id = uuid4()

    websocket_1 = AsyncMock()
    websocket_2 = AsyncMock()

    await manager.connect(websocket_1, tenant_id, user_id)
    await manager.connect(websocket_2, tenant_id, user_id)

    message = {"title": "New assignment"}

    delivered = await manager.send_to_user(
        tenant_id,
        user_id,
        message,
    )

    assert delivered == 2
    websocket_1.send_json.assert_awaited_once_with(message)
    websocket_2.send_json.assert_awaited_once_with(message)


@pytest.mark.asyncio
async def test_message_is_not_delivered_to_another_tenant():
    manager = ConnectionManager()

    tenant_1 = uuid4()
    tenant_2 = uuid4()
    user_id = uuid4()

    websocket_1 = AsyncMock()
    websocket_2 = AsyncMock()

    await manager.connect(websocket_1, tenant_1, user_id)
    await manager.connect(websocket_2, tenant_2, user_id)

    message = {"title": "Tenant-specific notification"}

    delivered = await manager.send_to_user(
        tenant_1,
        user_id,
        message,
    )

    assert delivered == 1

    websocket_1.send_json.assert_awaited_once_with(message)
    websocket_2.send_json.assert_not_awaited()


@pytest.mark.asyncio
async def test_failed_connection_is_removed():
    manager = ConnectionManager()

    tenant_id = uuid4()
    user_id = uuid4()

    websocket = AsyncMock()
    websocket.send_json.side_effect = WebSocketDisconnect()

    await manager.connect(websocket, tenant_id, user_id)

    delivered = await manager.send_to_user(
        tenant_id,
        user_id,
        {"title": "Test"},
    )

    assert delivered == 0
    assert await manager.get_connection_count(tenant_id, user_id) == 0


@pytest.mark.asyncio
async def test_connection_cleanup_does_not_affect_other_users():
    manager = ConnectionManager()

    tenant_id = uuid4()
    user_1 = uuid4()
    user_2 = uuid4()

    websocket_1 = AsyncMock()
    websocket_2 = AsyncMock()

    await manager.connect(websocket_1, tenant_id, user_1)
    await manager.connect(websocket_2, tenant_id, user_2)

    await manager.disconnect(websocket_1, tenant_id, user_1)

    assert await manager.get_connection_count(tenant_id, user_1) == 0
    assert await manager.get_connection_count(tenant_id, user_2) == 1


@pytest.mark.asyncio
async def test_invalid_ticket_is_rejected(monkeypatch):
    redis = AsyncMock()
    redis.getdel.return_value = None

    manager = AsyncMock()

    monkeypatch.setattr(websocket_routes, "get_redis", lambda: redis)
    monkeypatch.setattr(websocket_routes, "manager", manager)

    websocket = AsyncMock()

    await websocket_routes.notification_websocket(
        websocket,
        "invalid-ticket",
    )

    redis.getdel.assert_awaited_once_with(
        "ws_ticket:invalid-ticket"
    )
    websocket.close.assert_awaited_once_with(code=1008)
    manager.connect.assert_not_awaited()


@pytest.mark.asyncio
async def test_expired_ticket_is_rejected(monkeypatch):
    redis = AsyncMock()
    redis.getdel.return_value = None

    manager = AsyncMock()

    monkeypatch.setattr(websocket_routes, "get_redis", lambda: redis)
    monkeypatch.setattr(websocket_routes, "manager", manager)

    websocket = AsyncMock()

    await websocket_routes.notification_websocket(
        websocket,
        "expired-ticket",
    )

    websocket.close.assert_awaited_once_with(code=1008)
    manager.connect.assert_not_awaited()


@pytest.mark.asyncio
async def test_ticket_is_single_use(monkeypatch):
    tenant_id = uuid4()
    user_id = uuid4()

    ticket_data = json.dumps({
        "tenant_id": str(tenant_id),
        "user_id": str(user_id),
    })

    redis = AsyncMock()
    redis.getdel.side_effect = [ticket_data, None]

    manager = AsyncMock()

    monkeypatch.setattr(websocket_routes, "get_redis", lambda: redis)
    monkeypatch.setattr(websocket_routes, "manager", manager)

    first_websocket = AsyncMock()
    first_websocket.receive_text.side_effect = WebSocketDisconnect()

    await websocket_routes.notification_websocket(
        first_websocket,
        "single-use-ticket",
    )

    manager.connect.assert_awaited_once_with(
        first_websocket,
        tenant_id,
        user_id,
    )
    manager.disconnect.assert_awaited_once_with(
        first_websocket,
        tenant_id,
        user_id,
    )

    second_websocket = AsyncMock()

    await websocket_routes.notification_websocket(
        second_websocket,
        "single-use-ticket",
    )

    second_websocket.close.assert_awaited_once_with(code=1008)

    assert redis.getdel.await_count == 2
    assert manager.connect.await_count == 1


@pytest.mark.asyncio
async def test_malformed_ticket_identity_is_rejected(monkeypatch):
    redis = AsyncMock()
    redis.getdel.return_value = json.dumps({
        "tenant_id": "invalid-uuid",
        "user_id": str(uuid4()),
    })

    manager = AsyncMock()

    monkeypatch.setattr(websocket_routes, "get_redis", lambda: redis)
    monkeypatch.setattr(websocket_routes, "manager", manager)

    websocket = AsyncMock()

    await websocket_routes.notification_websocket(
        websocket,
        "malformed-ticket",
    )

    websocket.close.assert_awaited_once_with(code=1008)
    manager.connect.assert_not_awaited()
