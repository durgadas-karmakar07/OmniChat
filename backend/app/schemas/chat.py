"""Request models for the chat API."""

from typing import Literal

from pydantic import BaseModel, Field

from app.llm.registry import ProviderId


class ChatMessage(BaseModel):
    """A single message in a conversation."""

    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)


class ChatRequest(BaseModel):
    """Body of a streaming chat request."""

    provider: ProviderId
    model: str = Field(min_length=1, examples=["openai/gpt-oss-20b"])
    messages: list[ChatMessage] = Field(min_length=1)
