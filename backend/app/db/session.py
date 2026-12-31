"""The connection to the database."""

import logging
import ssl
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated, Any

import certifi
from alembic import command
from alembic.config import Config
from alembic.script.revision import ResolutionError
from alembic.util import CommandError
from fastapi import Depends
from sqlalchemy import URL, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings

ALEMBIC_SETTINGS = Path(__file__).parents[2] / "alembic.ini"

logger = logging.getLogger(__name__)


def read_address(address: str) -> tuple[URL, dict[str, Any]]:
    """Translate an address as database hosts show it into what the asyncpg driver expects."""
    url = make_url(address).set(drivername="postgresql+asyncpg")

    options: dict[str, Any] = {}
    if url.query.get("sslmode") in ("require", "verify-ca", "verify-full"):
        # Encrypt the connection, and check that the other side really is the database.
        options["ssl"] = ssl.create_default_context(cafile=certifi.where())
    url = url.difference_update_query(["sslmode", "channel_binding"])

    if url.host and url.host.endswith(".neon.tech"):
        # Neon offers an address with a connection pool in front of the database. This app
        # has a pool of its own, and changing tables needs a direct connection.
        url = url.set(host=url.host.replace("-pooler.", "."))
    return url, options


def create_engine(**options: Any) -> AsyncEngine:
    """Prepare connections to the database. The first query opens one."""
    url, connect_args = read_address(settings.database_url.get_secret_value())
    # Errors would otherwise quote the values of a query, and so what people wrote.
    return create_async_engine(url, connect_args=connect_args, hide_parameters=True, **options)


# A hosted database closes connections that nobody uses, so each one is tested before use.
engine = create_engine(pool_pre_ping=True)
new_session = async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """Give a request its own session. Changes that are not committed are undone."""
    async with new_session() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


def update_tables() -> None:
    """Run the migrations that this database has not had yet.

    The database can also be newer than this code. That happens when a newer copy of the app,
    for example on a developer's computer, uses the same database and has updated it already.
    Migrations add things without breaking older code, so this copy then starts as usual.
    """
    try:
        command.upgrade(Config(ALEMBIC_SETTINGS), "head")
    except CommandError as error:
        # Alembic found the name of a migration in the database that is not among its files.
        if not isinstance(error.__cause__, ResolutionError):
            raise
        logger.warning("The database is newer than this version of the app. Nothing was changed.")
