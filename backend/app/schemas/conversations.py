"""What the API tells about saved chats."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class ConversationSummary(BaseModel):
    """A chat, as the list of chats shows it."""

    id: UUID
    title: str


class Turn(BaseModel):
    """One question of a chat together with its answer."""

    id: UUID
    question: str
    answer: str
    provider: str
    model: str
    model_name: str
    answered_by: str | None
    status: Literal["writing", "finished", "cut_off", "refused", "stopped", "failed"]
    problem: str | None
    input_tokens: int | None
    output_tokens: int | None
