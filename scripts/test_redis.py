import asyncio

from app.core.redis import connect_redis, close_redis


async def main():
    try:
        await connect_redis()
        print("Redis connection test: PASSED")
    finally:
        await close_redis()


if __name__ == "__main__":
    asyncio.run(main())