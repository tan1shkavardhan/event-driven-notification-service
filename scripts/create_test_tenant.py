import asyncio
import secrets

from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models.tenant import Tenant
from app.core.security import hash_api_key


async def create_tenant():
    tenant_slug = "test-app"
    api_key = f"{tenant_slug}.{secrets.token_urlsafe(32)}"

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Tenant).where(Tenant.slug == tenant_slug)
        )

        tenant = result.scalar_one_or_none()

        if tenant:
            print("Test tenant already exists.")
            print("Create a new tenant or implement API-key rotation.")
            return

        tenant = Tenant(
            name="Test Application",
            slug=tenant_slug,
            api_key_hash=hash_api_key(api_key)
        )

        db.add(tenant)
        await db.commit()

        print("\nTenant created successfully.")
        print(f"Tenant slug: {tenant_slug}")
        print(f"API Key: {api_key}")


if __name__ == "__main__":
    asyncio.run(create_tenant())