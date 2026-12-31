"""Tells Alembic where the database is and which tables the app needs."""

import asyncio

from alembic import context
from sqlalchemy import Connection, NullPool

from app.db.models import Base
from app.db.session import create_engine


def run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def main() -> None:
    engine = create_engine(poolclass=NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(run_migrations)
    await engine.dispose()


asyncio.run(main())
