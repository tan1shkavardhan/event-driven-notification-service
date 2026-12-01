import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.events import router as events_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.websocket import router as websocket_router
from app.core.config import settings
from app.core.redis import close_redis, connect_redis, get_redis
from app.db.session import engine, get_db
from app.delivery.realtime import realtime_subscriber

logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    subscriber_task = None
    redis_connected = False

    try:
        await connect_redis()
        redis_connected = True
        subscriber_task = asyncio.create_task(
            realtime_subscriber(),
            name="notification-realtime-subscriber",
        )
        logger.info("Application startup complete")
        yield
    finally:
        if subscriber_task is not None:
            subscriber_task.cancel()
            with suppress(asyncio.CancelledError):
                await subscriber_task

        if redis_connected:
            await close_redis()

        await engine.dispose()
        logger.info("Application shutdown complete")


app = FastAPI(
    title=settings.APP_NAME,
    description="A generic, event-driven notification microservice.",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(events_router, prefix="/api/v1")
app.include_router(notifications_router, prefix="/api/v1")
app.include_router(websocket_router, prefix="/api/v1")


@app.get("/", tags=["General"])
async def root():
    return {
        "service": settings.APP_NAME,
        "status": "running",
        "version": "1.0.0",
    }


@app.get("/health", tags=["Health"])
async def health_check():
    return {"status": "healthy"}


@app.get("/health/database", tags=["Health"])
async def database_health(db: AsyncSession = Depends(get_db)):
    try:
        await db.execute(text("SELECT 1"))
        return {"status": "healthy", "database": "connected"}
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Database connection failed",
        ) from exc


@app.get("/health/redis", tags=["Health"])
async def redis_health():
    try:
        await get_redis().ping()
        return {"status": "healthy", "redis": "connected"}
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Redis connection failed",
        ) from exc


@app.get("/health/ready", tags=["Health"])
async def readiness_check(db: AsyncSession = Depends(get_db)):
    try:
        await db.execute(text("SELECT 1"))
        await get_redis().ping()
        return {"status": "ready", "database": "connected", "redis": "connected"}
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="One or more dependencies are unavailable",
        ) from exc
