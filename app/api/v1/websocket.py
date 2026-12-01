import json
import secrets

from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_tenant
from app.core.redis import get_redis
from app.db.session import get_db
from app.models.user import User
from app.models.tenant import Tenant
from app.websocket.manager import manager


router = APIRouter(tags=["WebSocket"])

TICKET_EXPIRY = 60


@router.post("/notifications/ws-ticket")
async def create_websocket_ticket(
    external_user_id: str,
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(User).where(
            User.tenant_id == tenant.id,
            User.external_user_id == external_user_id,
            User.is_active.is_(True),
        )
    )

    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active user not found",
        )

    ticket = secrets.token_urlsafe(32)

    redis = get_redis()

    await redis.set(
        f"ws_ticket:{ticket}",
        json.dumps({
            "tenant_id": str(tenant.id),
            "user_id": str(user.id),
        }),
        ex=TICKET_EXPIRY,
        nx=True,
    )

    return {
        "ticket": ticket,
        "expires_in": TICKET_EXPIRY,
    }


@router.websocket("/notifications/ws")
async def notification_websocket(
    websocket: WebSocket,
    ticket: str,
):
    redis = get_redis()

    # Atomically retrieve and delete the one-time ticket.
    ticket_data = await redis.getdel(f"ws_ticket:{ticket}")

    if not ticket_data:
        await websocket.close(code=1008)
        return

    try:
        identity = json.loads(ticket_data)
        tenant_id = UUID(identity["tenant_id"])
        user_id = UUID(identity["user_id"])
    except (ValueError, KeyError, TypeError):
        await websocket.close(code=1008)
        return

    await manager.connect(
        websocket,
        tenant_id,
        user_id,
    )

    try:
        while True:
            # Keep the connection alive.
            # Client messages are not used for notification delivery.
            await websocket.receive_text()

    except WebSocketDisconnect:
        pass

    finally:
        await manager.disconnect(
            websocket,
            tenant_id,
            user_id,
        )