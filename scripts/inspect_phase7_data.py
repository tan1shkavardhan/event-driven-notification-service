import asyncio

from sqlalchemy import select, func

from app.db.session import AsyncSessionLocal
from app.models.tenant import Tenant
from app.models.user import User
from app.models.event import Event
from app.models.notif_template import NotificationTemplate
from app.models.notification import Notification


async def main():
    async with AsyncSessionLocal() as db:
        tenants = (
            await db.execute(select(Tenant))
        ).scalars().all()

        if not tenants:
            print("No tenants found.")
            return

        for tenant in tenants:
            print("\n" + "=" * 45)
            print(f"Tenant: {tenant.name}")
            print(f"Slug: {tenant.slug}")
            print(f"ID: {tenant.id}")
            print(f"Active: {tenant.is_active}")

            models = [
                ("Users", User),
                ("Events", Event),
                ("Templates", NotificationTemplate),
                ("Notifications", Notification),
            ]

            for label, model in models:
                count = await db.scalar(
                    select(func.count())
                    .select_from(model)
                    .where(model.tenant_id == tenant.id)
                )
                print(f"{label}: {count}")


if __name__ == "__main__":
    asyncio.run(main())