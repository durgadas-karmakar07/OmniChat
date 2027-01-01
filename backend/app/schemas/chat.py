"""Request models for the chat API."""

from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, Field

from app.core.text import repair
from app.llm.registry import ProviderId


def _repair(value: Any) -> Any:
    return repair(value) if isinstance(value, str) else value


# Without the repair, half an emoji is refused with an error that repeats it, and can't be sent.
Text = Annotated[str, BeforeValidator(_repair), Field(min_length=1)]

# No company has longer names. The database could not even find a limit by a very long one.
Name = Annotated[Text, Field(max_length=300)]


class ChatRequest(BaseModel):
    """Body of a streaming chat request.

    The browser makes up both ids. That lets it show a new chat before the server has replied,
    and ask the same question again by sending the same id once more.
    """

    conversation_id: UUID
    question_id: UUID
    question: Text
    provider: ProviderId
    model: Name = Field(examples=["openai/gpt-oss-20b"])
    model_name: Name = Field(examples=["gpt-oss-20b"])
