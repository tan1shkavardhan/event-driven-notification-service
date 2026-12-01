import json
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_tenant
from app.core.config import settings
from app.db.session import get_db
from app.models.event import Event
from app.models.outbox import EventOutbox
from app.models.tenant import Tenant
from app.schemas.event import EventCreate, EventResponse


router = APIRouter(prefix="/events", tags=["Events"])


@router.post(
    "",
    response_model=EventResponse,
    status_code=status.HTTP_202_ACCEPTED
)
async def ingest_event(
    event_data: EventCreate,
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db)
):
    # 1. Check for duplicate events within the tenant.
    result = await db.execute(
        select(Event).where(
            Event.tenant_id == tenant.id,
            Event.event_id == event_data.event_id
        )
    )

    existing_event = result.scalar_one_or_none()

    if existing_event:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An event with this event_id already exists"
        )

    # 2. Create the event.
    new_event = Event(
        tenant_id=tenant.id,
        event_id=event_data.event_id,
        event_type=event_data.event_type,
        payload=event_data.payload
    )

    db.add(new_event)

    try:
        # Generate the event UUID before creating the outbox message.
        await db.flush()

        # 3. Prepare the Redis Stream message.
        message = {
            "event_id": str(new_event.event_id),
            "event_uuid": str(new_event.id),
            "tenant_id": str(new_event.tenant_id),
            "event_type": new_event.event_type,
            "payload": json.dumps(new_event.payload)
        }

        # 4. Save the outgoing message in the same transaction.
        outbox_entry = EventOutbox(
            tenant_id=tenant.id,
            event_id=new_event.id,
            stream_name=settings.REDIS_STREAM_KEY,
            message=message,
            status="PENDING"
        )

        db.add(outbox_entry)

        # 5. Commit both records atomically.
        await db.commit()
        await db.refresh(new_event)

    except IntegrityError:
        await db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An event with this event_id already exists"
        )

    return new_event