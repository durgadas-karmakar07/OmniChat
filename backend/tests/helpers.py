"""Stand-ins for the people and companies around the API: Google, a browser and a provider."""

import asyncio
import base64
import json
import threading
import time
from collections.abc import AsyncGenerator, Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import httpx2
import jwt
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Request, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import settings
from app.llm.base import Attempt, ChatChunk, LLMAdapter, Message, Model, ProviderError

# Plays the part of the key that Google signs tokens with.
google_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

# What some models cost at the end of 2026, in US dollars per million tokens. The tests count
# with these, so that they still pass when prices.json has new prices.
PRICES = json.loads(
    """{
    "anthropic": {
        "claude-opus-5-6": {"input": 4, "output": 20, "cache_read": 0.2, "cache_write": 5},
        "claude-opus-4-8": {"input": 5, "output": 25, "cache_read": 0.5, "cache_write": 6.25}
    },
    "deepseek": {"deepseek-flash": {"input": 0.15, "output": 0.6, "cache_read": 0.003}},
    "gemini": {"gemini-helium": {"input": 1.5, "output": 7.5, "cache_read": 0.075}},
    "groq": {"openai/gpt-oss-20b": {"input": 0.17, "output": 0.36, "cache_read": 0.09}},
    "mistral": {"mistral-small-latest": {"input": 0.15, "output": 0.6}},
    "openai": {
        "gpt-6-luna": {
            "input": 0.1, "output": 0.5, "cache_read": 0.01, "cache_write": 0.125,
            "long_prompts": [{"over": 272000, "input": 0.2, "output": 0.75, "cache_read": 0.02}]
        }
    }
    }""",
    parse_float=Decimal,
    parse_int=Decimal,
)

# Which models can look at photos. Nobody knows it about any other model.
SEES_PHOTOS = {"groq": {"blind-1": False, "seeing-1": True}, "openai": {"gpt-6-luna": True}}

# As short as a JPEG can be for this API, which only looks at how it begins.
JPEG = b"\xff\xd8\xff\xe0 a photo"


@contextmanager
def serve(app: ASGIApp) -> Iterator[str]:
    """Run an app as a real server in the background. Gives its address."""
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        assert thread.is_alive(), "The server could not start. The reason is in the output."
        time.sleep(0.05)

    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"

    server.should_exit = True
    thread.join()


def make_token(key: rsa.RSAPrivateKey = google_key, **changes: Any) -> str:
    """Make the token that a browser gets from Firebase when someone new signs in."""
    project, now, uid = settings.firebase_project_id, int(time.time()), uuid4().hex
    claims = {
        "iss": f"https://securetoken.google.com/{project}",
        "aud": project,
        "sub": uid,
        "email": f"{uid}@example.com",
        "iat": now,
        "exp": now + 3600,
    }
    return jwt.encode(claims | changes, key, algorithm="RS256", headers={"kid": "test"})


class Browser(httpx2.Client):
    """The website as one signed-in user has it open."""

    def __init__(self, api_address: str) -> None:
        headers = {"Authorization": f"Bearer {make_token()}"}
        super().__init__(base_url=api_address, headers=headers, timeout=30)

    def chats(self) -> list[dict[str, Any]]:
        return self.get("/api/conversations").json()

    def turns(self, chat_id: UUID) -> list[dict[str, Any]]:
        return self.get(f"/api/conversations/{chat_id}").json()

    def usage(
        self, first_day: str = "2020-01-01", last_day: str = "2099-12-31", timezone: str = "UTC"
    ) -> dict[str, Any]:
        days = {"from": first_day, "to": last_day, "timezone": timezone}
        response = self.get("/api/usage/summary", params=days)
        assert response.status_code == 200, response.text
        return response.json()

    def limits(self) -> list[dict[str, Any]]:
        return self.get("/api/usage/limits").json()

    def add(self, kind: str = "file", name: str = "notes.txt", **parts: Any) -> str:
        """Add a photo, a file or a page to the question that is being written. Gives its id."""
        if kind == "photo":
            parts = {"photo": base64.b64encode(JPEG).decode()} | parts
        else:
            parts = {"text": "Some notes."} | parts
        if kind == "link":
            parts = {"address": "https://example.com/"} | parts
        response = self.post("/api/attachments", json={"kind": kind, "name": name} | parts)
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def ask(
        self,
        chat_id: UUID,
        question: str,
        question_id: UUID | None = None,
        leave: bool = False,
        provider: str = "groq",
        model: str = "demo-1",
        model_name: str = "Demo One",
        key: str | bytes = "test-key-0123456789",
        **more: Any,
    ) -> httpx2.Response:
        """Ask a question. This waits for the whole answer, or leaves as soon as it begins."""
        body = {
            "conversation_id": str(chat_id),
            "question_id": str(question_id or uuid4()),
            "question": question,
            "provider": provider,
            "model": model,
            "model_name": model_name,
            **more,
        }
        # Browsers write JSON like this, which lets even half an emoji through.
        content = json.dumps(body)
        headers = {"X-Provider-Key": key, "Content-Type": "application/json"}
        with self.stream("POST", "/api/chat/stream", content=content, headers=headers) as response:
            if leave:
                next(response.iter_lines())
            else:
                response.read()
        return response


def read_events(response: httpx2.Response) -> list[dict[str, Any]]:
    """Take the events out of a streamed answer."""
    lines = response.text.splitlines()
    return [json.loads(line.removeprefix("data: ")) for line in lines if line]


def read_limits(browser: Browser) -> list[tuple[Any, ...]]:
    """The limits of the only model that has some, each with the number of seconds until it is full again."""
    [model] = browser.limits()
    seen_at = datetime.fromisoformat(model["seen_at"])
    assert abs(datetime.now(UTC) - seen_at) < timedelta(seconds=10)
    rows = []
    for limit in model["limits"]:
        *numbers, resets_at = limit.values()
        if resets_at:
            resets_at = round((datetime.fromisoformat(resets_at) - seen_at).total_seconds())
        rows.append((*numbers, resets_at))
    return rows


def token(text: str) -> ChatChunk:
    return {"type": "token", "text": text}


def answer(
    *pieces: str,
    reason: str = "finished",
    attempts: Sequence[Attempt] = (Attempt("demo-1", input_tokens=12, output_tokens=3),),
) -> list[ChatChunk]:
    """A complete answer that arrives in these pieces."""
    return [
        *map(token, pieces),
        {"type": "usage", "attempts": list(attempts)},
        {"type": "done", "reason": reason, "message": "", "answered_by": None},
    ]


class PretendProvider(LLMAdapter):
    """Stands in for an AI company. A test decides with `reply` what it answers."""

    def __init__(self) -> None:
        # The parts of the answer. A number is a pause in seconds, and an error ends it.
        self.reply: list[ChatChunk | float | ProviderError] = answer("Hello.")
        # What it was asked last.
        self.last_messages: list[Message] = []

    async def list_models(self, api_key: str) -> list[Model]:
        return [Model(id="demo-1", name="Demo One")]

    async def stream(
        self, model: str, messages: list[Message], api_key: str
    ) -> AsyncGenerator[ChatChunk, None]:
        self.last_messages = messages
        if isinstance(self.reply[0], ProviderError):
            raise self.reply[0]
        return self._read()

    async def _read(self) -> AsyncGenerator[ChatChunk, None]:
        for part in self.reply:
            if isinstance(part, ProviderError):
                raise part
            if isinstance(part, float):
                await asyncio.sleep(part)
            else:
                yield part


class PretendServer:
    """Stands in for the server of a company. A test decides with `reply` what it sends."""

    def __init__(self) -> None:
        self.reply: ASGIApp = Response()
        self.requests: list[Request] = []

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        self.requests.append(Request(scope))
        await self.reply(scope, receive, send)
