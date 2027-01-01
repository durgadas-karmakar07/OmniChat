"""What the tests share: a running API with a database of its own, users and a provider."""

import asyncio
from collections.abc import Callable, Iterator

import pytest
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pydantic import SecretStr
from sqlalchemy import NullPool, make_url, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings

# The tests must never touch real chats. They get a second database on the same server, with
# "_test" behind the name of the real one. Every run deletes it and starts with an empty one.
real_address = settings.database_url.get_secret_value()
test_url = make_url(real_address)
test_url = test_url.set(database=f"{test_url.database}_test")
settings.database_url = SecretStr(test_url.render_as_string(hide_password=False))

# The app reads the address of the database when it is imported, so this has to come after it.
from app.db.session import read_address
from app.llm.anthropic_adapter import AnthropicAdapter
from app.llm.base import LLMAdapter
from app.llm.openai_compat import OpenAICompatAdapter
from app.llm.registry import OPENAI_COMPATIBLE, ProviderId
from app.main import app
from app.usage.prices import price_list
from tests.helpers import (
    PRICES,
    SEES_PHOTOS,
    Browser,
    PretendProvider,
    PretendServer,
    google_key,
    serve,
)


async def create_test_database() -> None:
    url, connect_args = read_address(real_address)
    engine = create_async_engine(
        url, connect_args=connect_args, poolclass=NullPool, isolation_level="AUTOCOMMIT"
    )
    async with engine.connect() as connection:
        name = f'"{test_url.database}"'
        await connection.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        await connection.execute(text(f"CREATE DATABASE {name}"))


@pytest.fixture(scope="session")
def api_address() -> Iterator[str]:
    """Start the API. It is a real server, so that a test can also hang up on it."""
    asyncio.run(create_test_database())
    with serve(app) as address:
        yield address


@pytest.fixture(autouse=True)
def google_public_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give the API our own public key instead of downloading the ones of Google."""
    public_key = google_key.public_key().public_bytes(
        Encoding.PEM, PublicFormat.SubjectPublicKeyInfo
    )
    monkeypatch.setattr(
        "google.oauth2.id_token._fetch_certs", lambda *_: {"test": public_key.decode()}
    )


@pytest.fixture(autouse=True)
def fixed_prices(monkeypatch: pytest.MonkeyPatch) -> None:
    """Count with a few prices that stay the same. What models can see stays the same too."""
    monkeypatch.setitem(price_list, "usd_per_million_tokens", PRICES)
    monkeypatch.setitem(price_list, "sees_photos", SEES_PHOTOS)
    monkeypatch.setattr("app.llm.sight.heard", {})


@pytest.fixture
def sign_in(api_address: str) -> Iterator[Callable[[], Browser]]:
    """Each call signs in someone new, and opens the website for them."""
    browsers: list[Browser] = []

    def open_browser() -> Browser:
        browsers.append(Browser(api_address))
        return browsers[-1]

    yield open_browser
    for browser in browsers:
        browser.close()


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> PretendProvider:
    """Let a pretend provider answer all questions."""
    pretend = PretendProvider()

    async def get_adapter(_provider: str) -> LLMAdapter:
        return pretend

    monkeypatch.setattr("app.api.chat.get_adapter", get_adapter)
    return pretend


@pytest.fixture(scope="session")
def pretend_server() -> Iterator[tuple[PretendServer, str]]:
    pretend = PretendServer()
    with serve(pretend) as address:
        yield pretend, address


@pytest.fixture
def company(
    pretend_server: tuple[PretendServer, str], monkeypatch: pytest.MonkeyPatch
) -> PretendServer:
    """Let a local server play all companies. The real adapters talk to it."""
    pretend, address = pretend_server

    async def get_adapter(provider: ProviderId) -> LLMAdapter:
        if provider == "anthropic":
            return AnthropicAdapter(address)
        return OpenAICompatAdapter(**OPENAI_COMPATIBLE[provider] | {"base_url": address})

    monkeypatch.setattr("app.api.chat.get_adapter", get_adapter)
    monkeypatch.setattr("app.api.models.get_adapter", get_adapter)
    monkeypatch.setattr("app.usage.account.get_adapter", get_adapter)
    return pretend
