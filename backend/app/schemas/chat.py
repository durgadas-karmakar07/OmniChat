"""Request models for the chat API."""

from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field

from app.llm.registry import ProviderId
from app.schemas.text import AnyText, Name

# In letters, as many as the text of a file can have.
LONGEST_QUESTION = 200_000


class ChatRequest(BaseModel):
    """Body of a streaming chat request.

    The browser makes up both ids. That lets it show a new chat before the server has replied,
    and ask the same question again by sending the same id once more.
    """

    conversation_id: UUID
    question_id: UUID
    # May only be empty if something was added to the question. The endpoint checks its length,
    # because the website has to tell this from other mistakes.
    question: AnyText
    provider: ProviderId
    model: Name = Field(examples=["openai/gpt-oss-20b"])
    model_name: Name = Field(examples=["gpt-oss-20b"])
    # What the user added to the question, in this order. Each of them only counts once.
    attachment_ids: Annotated[
        list[UUID], Field(max_length=10), AfterValidator(lambda ids: list(dict.fromkeys(ids)))
    ] = []
    # True if the user changed a question that was sent before. That deletes the questions below it,
    # so the browser names those that the user has seen there.
    is_edit: bool = False
    later_question_ids: list[UUID] = []
