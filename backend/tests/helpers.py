"""Stand-ins for the people and companies around the API: Google, a browser and a provider."""

import asyncio
import json
import time
from collections.abc import AsyncGenerator
from typing import Any
from uuid import UUID, uuid4

import httpx2
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.config import settings
from app.llm.base import ChatChunk, LLMAdapter, Model, ProviderError

# Plays the part of the key that Google signs tokens with.
google_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)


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

    def chats(self) -> list[dict[str, str]]:
        return self.get("/api/conversations").json()

    def turns(self, chat_id: UUID) -> list[dict[str, Any]]:
        return self.get(f"/api/conversations/{chat_id}").json()

    def ask(
        self, chat_id: UUID, question: str, question_id: UUID | None = None, leave: bool = False
    ) -> httpx2.Response:
        """Ask a question. This waits for the whole answer, or leaves as soon as it begins."""
        body = {
            "conversation_id": str(chat_id),
            "question_id": str(question_id or uuid4()),
            "question": question,
            "provider": "groq",
            "model": "demo-1",
            "model_name": "Demo One",
        }
        headers = {"X-Provider-Key": "test-key-0123456789"}
        with self.stream("POST", "/api/chat/stream", json=body, headers=headers) as response:
            if leave:
                next(response.iter_lines())
            else:
                response.read()
        return response


def read_events(response: httpx2.Response) -> list[dict[str, Any]]:
    """Take the events out of a streamed answer."""
    lines = response.text.splitlines()
    return [json.loads(line.removeprefix("data: ")) for line in lines if line]


def token(text: str) -> ChatChunk:
    return {"type": "token", "text": text}


def answer(*pieces: str, reason: str = "finished") -> list[ChatChunk]:
    """A complete answer that arrives in these pieces."""
    return [
        *map(token, pieces),
        {"type": "usage", "input": 12, "output": 3},
        {"type": "done", "reason": reason, "message": "", "answered_by": None},
    ]


class PretendProvider(LLMAdapter):
    """Stands in for an AI company. A test decides with `reply` what it answers."""

    def __init__(self) -> None:
        # The parts of the answer. A number is a pause in seconds, and an error ends it.
        self.reply: list[ChatChunk | float | ProviderError] = answer("Hello.")
        # What it was asked last.
        self.last_messages: list[dict[str, str]] = []

    async def list_models(self, api_key: str) -> list[Model]:
        return [Model(id="demo-1", name="Demo One")]

    async def stream(
        self, model: str, messages: list[dict[str, str]], api_key: str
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
