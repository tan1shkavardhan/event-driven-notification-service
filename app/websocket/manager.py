from collections import defaultdict
from typing import Any
from uuid import UUID
import asyncio

from fastapi import WebSocket
from starlette.websockets import WebSocketDisconnect


class ConnectionManager:
    """
    Manages multiple WebSocket connections for each tenant-user pair.

    A user can have multiple active connections, for example:
    - Multiple browser tabs
    - Multiple devices
    - Multiple active sessions
    """

    def __init__(self):
        self.active_connections: dict[
            tuple[UUID, UUID],
            set[WebSocket]
        ] = defaultdict(set)

        self.lock = asyncio.Lock()

    async def connect(
        self,
        websocket: WebSocket,
        tenant_id: UUID,
        user_id: UUID
    ):
        """
        Accept and register a WebSocket connection.
        """

        await websocket.accept()

        key = (tenant_id, user_id)

        async with self.lock:
            self.active_connections[key].add(websocket)

    async def disconnect(
        self,
        websocket: WebSocket,
        tenant_id: UUID,
        user_id: UUID
    ):
        """
        Remove a disconnected WebSocket connection.
        """

        key = (tenant_id, user_id)

        async with self.lock:
            connections = self.active_connections.get(key)

            if connections is None:
                return

            connections.discard(websocket)

            if not connections:
                self.active_connections.pop(key, None)

    async def send_to_user(
        self,
        tenant_id: UUID,
        user_id: UUID,
        message: dict[str, Any]
    ) -> int:
        """
        Send a JSON message to all active connections
        belonging to a specific tenant-user pair.

        Returns the number of successful deliveries.
        """

        key = (tenant_id, user_id)

        async with self.lock:
            connections = list(
                self.active_connections.get(key, set())
            )

        successful_deliveries = 0
        disconnected = []

        for websocket in connections:
            try:
                await websocket.send_json(message)
                successful_deliveries += 1

            except (WebSocketDisconnect, RuntimeError, OSError):
                disconnected.append(websocket)

        # Remove stale connections.
        for websocket in disconnected:
            await self.disconnect(
                websocket,
                tenant_id,
                user_id
            )

        return successful_deliveries

    async def get_connection_count(
        self,
        tenant_id: UUID,
        user_id: UUID
    ) -> int:
        """
        Return the number of active connections
        for a specific tenant-user pair.
        """

        key = (tenant_id, user_id)

        async with self.lock:
            return len(self.active_connections.get(key, set()))


# Shared connection manager instance.
manager = ConnectionManager()