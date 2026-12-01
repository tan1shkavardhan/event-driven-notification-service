import asyncio

from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models.tenant import Tenant
from app.models.user import User
from app.models.notif_template import NotificationTemplate
from app.models.notif_preference import NotificationPreference


TENANT_SLUG = "test-app"

TEST_USERS = [
    {
        "external_user_id": "student_101",
        "email": "student101@example.com",
        "full_name": "Student One",
    },
    {
        "external_user_id": "student_102",
        "email": "student102@example.com",
        "full_name": "Student Two",
    },
    {
        "external_user_id": "student_103",
        "email": "student103@example.com",
        "full_name": "Student Three",
    },
]


async def main():
    async with AsyncSessionLocal() as db:
        tenant_result = await db.execute(
            select(Tenant).where(Tenant.slug == TENANT_SLUG)
        )
        tenant = tenant_result.scalar_one_or_none()

        if tenant is None:
            raise RuntimeError("Test tenant not found.")

        if not tenant.is_active:
            raise RuntimeError("Test tenant is inactive.")

        users = {}

        for user_data in TEST_USERS:
            result = await db.execute(
                select(User).where(
                    User.tenant_id == tenant.id,
                    User.external_user_id
                    == user_data["external_user_id"],
                )
            )

            user = result.scalar_one_or_none()

            if user is None:
                user = User(
                    tenant_id=tenant.id,
                    **user_data,
                )
                db.add(user)

            users[user_data["external_user_id"]] = user

        await db.flush()

        # Create the notification template if it doesn't exist.
        template_result = await db.execute(
            select(NotificationTemplate).where(
                NotificationTemplate.tenant_id == tenant.id,
                NotificationTemplate.event_type
                == "assignment.published",
                NotificationTemplate.channel == "IN_APP",
            )
        )

        template = template_result.scalar_one_or_none()

        if template is None:
            template = NotificationTemplate(
                tenant_id=tenant.id,
                event_type="assignment.published",
                title_template="New Assignment: {assignment_title}",
                body_template=(
                    "A new assignment has been published for "
                    "{course}. Due date: {due_date}"
                ),
                channel="IN_APP",
                is_active=True,
            )
            db.add(template)

        # Disable IN_APP notifications for student_102.
        disabled_user = users["student_102"]

        preference_result = await db.execute(
            select(NotificationPreference).where(
                NotificationPreference.tenant_id == tenant.id,
                NotificationPreference.user_id == disabled_user.id,
                NotificationPreference.channel == "IN_APP",
            )
        )

        preference = preference_result.scalar_one_or_none()

        if preference is None:
            preference = NotificationPreference(
                tenant_id=tenant.id,
                user_id=disabled_user.id,
                channel="IN_APP",
                is_enabled=False,
            )
            db.add(preference)
        else:
            preference.is_enabled = False

        await db.commit()

        print("\nPhase 7 test data ready.")
        print(f"Tenant: {tenant.slug}")

        for external_id, user in users.items():
            print(f"User: {external_id} | {user.id}")

        print("Template: assignment.published / IN_APP")
        print("Preference: student_102 / IN_APP / DISABLED")


if __name__ == "__main__":
    asyncio.run(main())