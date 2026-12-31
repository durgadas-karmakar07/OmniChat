"""The address of the database is understood, and the migrations are complete."""

import asyncio
import ssl

from alembic import command
from alembic.config import Config
from sqlalchemy import NullPool, text

from app.db.session import ALEMBIC_SETTINGS, create_engine, read_address, update_tables


def test_the_address_that_neon_shows():
    url, options = read_address(
        "postgresql://me:p%40ss@ep-blue-sky-a1b2c3-pooler.ap-southeast-1.aws.neon.tech/neondb"
        "?sslmode=require&channel_binding=require"
    )

    assert url.drivername == "postgresql+asyncpg"
    assert url.password == "p@ss"
    # Without "-pooler", so that the app talks to the database itself.
    assert url.host == "ep-blue-sky-a1b2c3.ap-southeast-1.aws.neon.tech"
    assert not url.query
    assert options["ssl"].verify_mode == ssl.CERT_REQUIRED


def test_the_address_of_a_database_on_this_computer():
    url, options = read_address("postgresql://postgres:secret@localhost:5432/omnichat")

    assert (url.host, url.port, url.database) == ("localhost", 5432, "omnichat")
    assert options == {}


def test_every_change_to_the_models_has_a_migration(api_address):
    """If this fails, models.py was changed. Create a migration, as alembic.ini explains."""
    command.check(Config(ALEMBIC_SETTINGS))


def test_the_app_starts_with_a_database_that_is_newer(api_address):
    """The live API and a developer's computer can share a database. One of them updates first."""
    current = asyncio.run(set_revision("from_a_newer_version"))
    try:
        update_tables()
    finally:
        assert asyncio.run(set_revision(current)) == "from_a_newer_version"


async def set_revision(revision: str) -> str:
    """Write down which migration the database had last. Returns what was written there before."""
    engine = create_engine(poolclass=NullPool)
    async with engine.begin() as connection:
        before = await connection.scalar(text("SELECT version_num FROM alembic_version"))
        await connection.execute(
            text("UPDATE alembic_version SET version_num = :new"), {"new": revision}
        )
    await engine.dispose()
    return before
