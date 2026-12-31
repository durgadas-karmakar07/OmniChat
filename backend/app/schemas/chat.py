"""Request models for the chat API."""

from uuid import UUID

from pydantic import BaseModel, Field

from app.llm.registry import ProviderId


class ChatRequest(BaseModel):
    """Body of a streaming chat request.

    The browser makes up both ids. That lets it show a new chat before the server has replied,
    and ask the same question again by sending the same id once more.
    """

    conversation_id: UUID
    question_id: UUID
    question: str = Field(min_length=1)
    provider: ProviderId
    model: str = Field(min_length=1, examples=["openai/gpt-oss-20b"])
    model_name: str = Field(min_length=1, examples=["gpt-oss-20b"])
