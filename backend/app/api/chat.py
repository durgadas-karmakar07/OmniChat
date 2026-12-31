"""Streaming chat endpoint."""

import json
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import aclosing
from typing import Annotated, Any

from anyio import CancelScope
from fastapi import APIRouter, Header
from fastapi.responses import StreamingResponse
from sqlalchemy import Row

from app.api.conversations import chat_not_found
from app.core.auth import CurrentUser
from app.db.conversations import save_answer, save_question
from app.db.session import SessionDep
from app.llm.base import ProviderError
from app.llm.registry import get_adapter
from app.schemas.chat import ChatRequest

router = APIRouter(prefix="/api/chat", tags=["chat"])


def sse_event(payload: Mapping[str, Any]) -> str:
    """Format one Server-Sent Event: a data line followed by a blank line."""
    return f"data: {json.dumps(payload)}\n\n"


def to_messages(earlier: Sequence[Row], new_question: str) -> list[dict[str, str]]:
    """Put a chat into the shape that providers expect. It ends with the new question."""
    messages: list[dict[str, str]] = []
    turns = [(turn.question, turn.answer) for turn in earlier]
    for question, answer in [*turns, (new_question, "")]:
        if messages and messages[-1]["role"] == "user":
            # The previous question never got an answer. Some models only accept questions
            # and answers in strict alternation, so the two questions become one message.
            messages[-1]["content"] += f"\n\n{question}"
        else:
            messages.append({"role": "user", "content": question})
        if answer:
            messages.append({"role": "assistant", "content": answer})
    return messages


@router.post("/stream")
async def chat_stream(
    request: ChatRequest,
    user: CurrentUser,
    session: SessionDep,
    x_provider_key: Annotated[str, Header(min_length=1)],
) -> StreamingResponse:
    """Save a question, and stream the answer from the chosen provider as Server-Sent Events."""
    adapter = await get_adapter(request.provider)
    saved = await save_question(session, user, request)
    if saved is None:
        raise chat_not_found()
    answer_id, earlier = saved

    try:
        # This waits until the provider accepts the question, so an error such as an
        # invalid key can still be sent with a proper HTTP status code.
        chunks = await adapter.stream(
            model=request.model,
            messages=to_messages(earlier, request.question),
            api_key=x_provider_key,
        )
    except ProviderError as error:
        await save_answer(user, answer_id, "", status="failed", problem=error.code)
        raise

    async def events() -> AsyncIterator[str]:
        # From here on, status 200 has already been sent. An error can only reach
        # the browser as an event inside the stream.
        text = ""
        # This is how it ended if nothing else becomes known, because the browser left.
        result: dict[str, Any] = {"status": "stopped"}
        last_event: Mapping[str, Any] = {}
        try:
            async with aclosing(chunks):
                async for chunk in chunks:
                    if chunk["type"] == "done":
                        last_event = chunk
                        result |= {"status": chunk["reason"], "answered_by": chunk["answered_by"]}
                        if chunk["reason"] == "refused":
                            # What came before a refusal is incomplete and should not be used.
                            text = ""
                        break
                    if chunk["type"] == "token":
                        text += chunk["text"]
                    else:
                        result |= {"input_tokens": chunk["input"], "output_tokens": chunk["output"]}
                    yield sse_event(chunk)
        except ProviderError as error:
            last_event = {"type": "error", "code": error.code, "message": error.message}
            result |= {"status": "failed", "problem": error.code}
        finally:
            # When someone presses Stop or closes the page, this function is cancelled. The
            # shield lets it save what was written until then.
            with CancelScope(shield=True):
                await save_answer(user, answer_id, text, **result)

        # The browser hears that the answer has ended when it is safe in the database.
        yield sse_event(last_event)

    return StreamingResponse(events(), media_type="text/event-stream")
