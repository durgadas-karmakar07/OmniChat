"""What the API tells about saved chats."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.schemas.attachments import AttachmentSummary


class ConversationSummary(BaseModel):
    """A chat, as the list of chats shows it."""

    id: UUID
    title: str
    # Everything the chat ever cost, with answers that were replaced. None if nobody knows.
    cost_usd: float | None
    # True if a part of this cost is a guess or is not known.
    estimated: bool


class Turn(BaseModel):
    """One question of a chat together with its answer."""

    id: UUID
    question: str
    attachments: list[AttachmentSummary]
    answer: str
    provider: str
    model: str
    model_name: str
    answered_by: str | None
    status: Literal["writing", "finished", "cut_off", "refused", "stopped", "failed"]
    problem: str | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    # True if the provider did not count the tokens, so they and the cost are a guess.
    estimated: bool
