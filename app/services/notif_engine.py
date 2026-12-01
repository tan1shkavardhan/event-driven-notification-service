from collections.abc import Mapping
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.event import Event
from app.models.user import User
from app.models.notif_template import NotificationTemplate
from app.models.notif_preference import NotificationPreference
from app.models.notification import Notification


class TemplateValues(dict):
    """Preserve unknown template placeholders instead of raising KeyError."""

    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def render_template(template: str, payload: Mapping[str, Any]) -> str:
    try:
        rendered = template.format_map(TemplateValues(payload))
    except (ValueError, TypeError) as exc:
        raise ValueError(
            f"Unable to render notification template: {exc}"
        ) from exc

    return rendered.strip()


async def process_notification_event(
    db: AsyncSession,
    event: Event,
) -> dict[str, int]:
    """
    Resolve recipients, apply templates and preferences,
    and insert notifications idempotently.

    The caller owns the transaction and must commit or roll it back.
    """

    payload = event.payload or {}
    recipient_ids = payload.get("recipient_ids")

    if not isinstance(recipient_ids, list) or not recipient_ids:
        raise ValueError(
            "Event payload must contain a non-empty recipient_ids list"
        )

    if any(
        not isinstance(recipient_id, str) or not recipient_id.strip()
        for recipient_id in recipient_ids
    ):
        raise ValueError(
            "Every recipient_id must be a non-empty string"
        )

    recipient_ids = list(dict.fromkeys(
        recipient_id.strip() for recipient_id in recipient_ids
    ))

    # Resolve only active users belonging to this event's tenant.
    users_result = await db.execute(
        select(User).where(
            User.tenant_id == event.tenant_id,
            User.external_user_id.in_(recipient_ids),
            User.is_active.is_(True),
        )
    )
    users = users_result.scalars().all()

    resolved_ids = {user.external_user_id for user in users}
    missing_ids = set(recipient_ids) - resolved_ids

    if missing_ids:
        raise ValueError(
            "Recipients not found or inactive in this tenant: "
            + ", ".join(sorted(missing_ids))
        )

    # Find active templates for this tenant and event type.
    templates_result = await db.execute(
        select(NotificationTemplate).where(
            NotificationTemplate.tenant_id == event.tenant_id,
            NotificationTemplate.event_type == event.event_type,
            NotificationTemplate.is_active.is_(True),
        )
    )
    templates = templates_result.scalars().all()

    if not templates:
        raise ValueError(
            f"No active notification template found for "
            f"event type '{event.event_type}'"
        )

    channels = {template.channel for template in templates}

    # Load preferences for these users and configured channels.
    preferences_result = await db.execute(
        select(NotificationPreference).where(
            NotificationPreference.tenant_id == event.tenant_id,
            NotificationPreference.user_id.in_(
                [user.id for user in users]
            ),
            NotificationPreference.channel.in_(channels),
        )
    )
    preferences = {
        (preference.user_id, preference.channel): preference.is_enabled
        for preference in preferences_result.scalars().all()
    }

    inserted_count = 0
    skipped_count = 0

    for user in users:
        for template in templates:

            # No saved preference means enabled by default.
            enabled = preferences.get(
                (user.id, template.channel),
                True,
            )

            if not enabled:
                skipped_count += 1
                continue

            title = render_template(
                template.title_template,
                payload,
            )
            body = render_template(
                template.body_template,
                payload,
            )

            if not title or not body:
                raise ValueError(
                    "Rendered notification title and body cannot be empty"
                )

            if len(title) > 255:
                raise ValueError(
                    "Rendered notification title exceeds 255 characters"
                )

            statement = (
                insert(Notification)
                .values(
                    tenant_id=event.tenant_id,
                    user_id=user.id,
                    event_id=event.id,
                    title=title,
                    body=body,
                    channel=template.channel,
                    status="PENDING",
                    is_read=False,
                )
                .on_conflict_do_nothing(
                    constraint="uq_notification_event_user_channel"
                )
                .returning(Notification.id)
            )

            result = await db.execute(statement)

            if result.scalar_one_or_none() is not None:
                inserted_count += 1

    return {
        "recipients": len(users),
        "created": inserted_count,
        "skipped_by_preference": skipped_count,
    }
