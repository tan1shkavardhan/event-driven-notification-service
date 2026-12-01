from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.tenant import Tenant
from app.core.security import verify_api_key


async def get_current_tenant(
    api_key: str | None = Header(
        default=None,
        alias="X-API-Key"
    ),
    db: AsyncSession = Depends(get_db)
) -> Tenant:

    # 1. Check whether API key was provided
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key is missing"
        )

    # 2. Extract tenant slug
    try:
        tenant_slug, secret = api_key.split(".", 1)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key"
        )

    # 3. Find tenant using its slug
    result = await db.execute(
        select(Tenant).where(Tenant.slug == tenant_slug)
    )

    tenant = result.scalar_one_or_none()

    # 4. Verify tenant and API key
    if (
        tenant is None
        or not tenant.is_active
        or not verify_api_key(api_key, tenant.api_key_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key"
        )

    # 5. Return authenticated tenant
    return tenant