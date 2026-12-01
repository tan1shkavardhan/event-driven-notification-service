import uuid

from math import ceil

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Query,
    status,
)
from sqlalchemy import select, func, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_tenant
from app.db.session import get_db
from app.models.notification import Notification
from app.models.user import User
from app.models.tenant import Tenant
from app.schemas.notification import (
    NotificationListResponse,
    NotificationItem,
    UnreadCountResponse,
)
from sqlalchemy.dialects.postgresql import insert

from app.models.notif_preference import NotificationPreference

from app.schemas.notification import (
    NotificationPreferenceItem,
    NotificationPreferencesResponse,
    NotificationPreferenceUpdate,
)


router = APIRouter(
    prefix="/notifications",
    tags=["Notifications"],
)


@router.get(
    "/unread-count",
    response_model=UnreadCountResponse,
    status_code=status.HTTP_200_OK,
)
async def get_unread_count(
    external_user_id: str = Header(
        ...,
        alias="X-External-User-ID",
        min_length=1,
        max_length=150,
    ),
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    # Resolve the user within the authenticated tenant.
    user_result = await db.execute(
        select(User).where(
            User.tenant_id == tenant.id,
            User.external_user_id == external_user_id,
            User.is_active.is_(True),
        )
    )

    user = user_result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    # Count unread notifications.
    count_result = await db.execute(
        select(func.count(Notification.id)).where(
            Notification.tenant_id == tenant.id,
            Notification.user_id == user.id,
            Notification.is_read.is_(False),
        )
    )

    unread_count = count_result.scalar_one()

    return UnreadCountResponse(
        unread_count=unread_count
    )


@router.get(
    "",
    response_model=NotificationListResponse,
    status_code=status.HTTP_200_OK,
)
async def get_notifications(
    external_user_id: str = Header(
        ...,
        alias="X-External-User-ID",
        min_length=1,
        max_length=150,
    ),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    is_read: bool | None = Query(None),
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    """
    Retrieve notifications belonging to an authenticated
    tenant's external user.
    """

    # Resolve the user within the authenticated tenant.
    user_result = await db.execute(
        select(User).where(
            User.tenant_id == tenant.id,
            User.external_user_id == external_user_id,
            User.is_active.is_(True),
        )
    )

    user = user_result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    # Build tenant- and user-scoped notification query.
    filters = [
        Notification.tenant_id == tenant.id,
        Notification.user_id == user.id,
    ]

    if is_read is not None:
        filters.append(Notification.is_read == is_read)

    # Calculate total matching notifications.
    count_result = await db.execute(
        select(func.count(Notification.id)).where(*filters)
    )

    total = count_result.scalar_one()

    # Retrieve the requested page.
    offset = (page - 1) * page_size

    notifications_result = await db.execute(
        select(Notification)
        .where(*filters)
        .order_by(
            Notification.created_at.desc(),
            Notification.id.desc(),
        )
        .offset(offset)
        .limit(page_size)
    )

    notifications = notifications_result.scalars().all()

    # Calculate pagination metadata.
    total_pages = ceil(total / page_size) if total else 0

    return NotificationListResponse(
        notifications=notifications,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.patch(
    "/read-all",
    status_code=status.HTTP_200_OK,
)
async def mark_all_notifications_as_read(
    external_user_id: str = Header(
        ...,
        alias="X-External-User-ID",
        min_length=1,
        max_length=150,
    ),
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    """
    Mark all unread notifications belonging to the
    authenticated tenant's external user as read.
    """

    # 1. Resolve the user within the authenticated tenant.
    user_result = await db.execute(
        select(User).where(
            User.tenant_id == tenant.id,
            User.external_user_id == external_user_id,
            User.is_active.is_(True),
        )
    )

    user = user_result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    # 2. Update only this user's unread notifications.
    result = await db.execute(
        update(Notification)
        .where(
            Notification.tenant_id == tenant.id,
            Notification.user_id == user.id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True)
    )

    # 3. Commit the changes.
    updated_count = result.rowcount or 0

    await db.commit()

    return {
        "message": "All notifications marked as read",
        "updated_count": updated_count,
    }


@router.patch(
    "/{notification_id}/read",
    response_model=NotificationItem,
    status_code=status.HTTP_200_OK,
)
async def mark_notification_as_read(
    notification_id: uuid.UUID,
    external_user_id: str = Header(
        ...,
        alias="X-External-User-ID",
        min_length=1,
        max_length=150,
    ),
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    # Resolve the user within the authenticated tenant.
    user_result = await db.execute(
        select(User).where(
            User.tenant_id == tenant.id,
            User.external_user_id == external_user_id,
            User.is_active.is_(True),
        )
    )

    user = user_result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    # Find the notification belonging to this user and tenant.
    notification_result = await db.execute(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.tenant_id == tenant.id,
            Notification.user_id == user.id,
        )
    )

    notification = notification_result.scalar_one_or_none()

    if notification is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found",
        )

    # Update read status.
    if not notification.is_read:
        notification.is_read = True

        await db.commit()
        await db.refresh(notification)

    return notification


@router.get(
    "/preferences",
    response_model=NotificationPreferencesResponse,
    status_code=status.HTTP_200_OK,
)
async def get_notification_preferences(
    external_user_id: str = Header(
        ...,
        alias="X-External-User-ID",
        min_length=1,
        max_length=150,
    ),
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    # Resolve user within the authenticated tenant.
    user_result = await db.execute(
        select(User).where(
            User.tenant_id == tenant.id,
            User.external_user_id == external_user_id,
            User.is_active.is_(True),
        )
    )

    user = user_result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    # Retrieve stored preferences.
    result = await db.execute(
        select(NotificationPreference).where(
            NotificationPreference.tenant_id == tenant.id,
            NotificationPreference.user_id == user.id,
        )
    )

    stored_preferences = {
        preference.channel: preference.is_enabled
        for preference in result.scalars().all()
    }

    # Missing preferences default to enabled.
    preferences = [
        NotificationPreferenceItem(
            channel=channel,
            is_enabled=stored_preferences.get(channel, True),
        )
        for channel in ["IN_APP", "EMAIL"]
    ]

    return NotificationPreferencesResponse(
        preferences=preferences
    )

@router.put(
    "/preferences",
    response_model=NotificationPreferenceItem,
    status_code=status.HTTP_200_OK,
)
async def update_notification_preference(
    preference_data: NotificationPreferenceUpdate,
    external_user_id: str = Header(
        ...,
        alias="X-External-User-ID",
        min_length=1,
        max_length=150,
    ),
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    # Resolve user within the authenticated tenant.
    user_result = await db.execute(
        select(User).where(
            User.tenant_id == tenant.id,
            User.external_user_id == external_user_id,
            User.is_active.is_(True),
        )
    )

    user = user_result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    # Insert or update the preference.
    statement = (
        insert(NotificationPreference)
        .values(
            tenant_id=tenant.id,
            user_id=user.id,
            channel=preference_data.channel,
            is_enabled=preference_data.is_enabled,
        )
        .on_conflict_do_update(
            constraint="uq_user_notification_channel",
            set_={
                "is_enabled": preference_data.is_enabled,
            },
        )
        .returning(NotificationPreference)
    )

    result = await db.execute(statement)

    preference = result.scalar_one()

    await db.commit()
    await db.refresh(preference)

    return NotificationPreferenceItem(
        channel=preference.channel,
        is_enabled=preference.is_enabled,
    )