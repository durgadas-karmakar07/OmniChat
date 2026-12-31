"""The address of the database is understood, and the migrations are complete."""

import ssl

from alembic import command
from alembic.config import Config

from app.db.session import ALEMBIC_SETTINGS, read_address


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
