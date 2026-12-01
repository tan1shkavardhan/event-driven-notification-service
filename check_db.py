import asyncio
from sqlalchemy import text
from app.db.session import engine

async def main():
    async with engine.connect() as conn:
        result = await conn.execute(text("""
            SELECT
                current_database(),
                inet_server_port(),
                version()
        """))

        print(result.fetchone())

    await engine.dispose()

asyncio.run(main())