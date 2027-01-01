"""Streaming chat endpoint."""

import json
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import aclosing
from datetime import UTC, datetime
from typing import Annotated, Any

from anyio import CancelScope
from fastapi import APIRouter, Header
from fastapi.responses import StreamingResponse
from sqlalchemy import Row

from app.api.conversations import chat_not_found
from app.core.auth import CurrentUser
from app.db.conversations import save_answer, save_question
from app.db.session import SessionDep
from app.llm.base import Attempt, ProviderError
from app.llm.registry import get_adapter
from app.schemas.chat import ChatRequest
from app.usage.limits import Limit
from app.usage.prices import count_usage

router = APIRouter(prefix="/api/chat", tags=["chat"])


def sse_event(payload: Mapping[str, Any]) -> str:
    """Format one Server-Sent Event: a data line followed by a blank line."""
    # Amounts of money are Decimals, which JSON does not know.
    return f"data: {json.dumps(payload, default=float)}\n\n"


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
    messages = to_messages(earlier, request.question)

    try:
        # This waits until the provider accepts the question, so an error such as an
        # invalid key can still be sent with a proper HTTP status code.
        chunks = await adapter.stream(
            model=request.model,
            messages=messages,
            api_key=x_provider_key,
        )
    except ProviderError as error:
        await save_answer(
            user,
            request,
            answer_id,
            "",
            usage=None,
            limits=error.limits,
            seen_at=datetime.now(UTC),
            status="failed",
            problem=error.code,
        )
        raise

    async def events() -> AsyncIterator[str]:
        # From here on, status 200 has already been sent. An error can only reach
        # the browser as an event inside the stream.
        text = ""
        # What the provider bills. It stays None if the provider does not say it in time.
        attempts: list[Attempt] | None = None
        limits: Sequence[Limit] = ()
        seen_at = datetime.now(UTC)
        # This is how it ended if nothing else becomes known, because the browser left.
        result: dict[str, Any] = {"status": "stopped"}
        last_event: Mapping[str, Any] = {}
        try:
            async with aclosing(chunks):
                async for chunk in chunks:
                    if chunk["type"] == "token":
                        text += chunk["text"]
                        yield sse_event(chunk)
                    elif chunk["type"] == "limits":
                        limits = chunk["limits"]
                    elif chunk["type"] == "usage":
                        attempts = chunk["attempts"]
                    else:
                        last_event = chunk
                        result |= {"status": chunk["reason"], "answered_by": chunk["answered_by"]}
                        break
        except ProviderError as error:
            last_event = {"type": "error", "code": error.code, "message": error.message}
            result |= {"status": "failed", "problem": error.code}
            limits = error.limits or limits
        finally:
            usage = None
            # A provider that fails before the first word does not bill anything.
            if text or result["status"] != "failed":
                usage = count_usage(request.provider, request.model, messages, text, attempts)
            if result["status"] == "refused":
                # What came before a refusal is incomplete and should not be used.
                text = ""
            # When someone presses Stop or closes the page, this function is cancelled. The
            # shield lets it save what was written until then.
            with CancelScope(shield=True):
                await save_answer(user, request, answer_id, text, usage, limits, seen_at, **result)

        # The browser hears that the answer has ended when it is safe in the database.
        if usage and last_event["type"] == "done":
            yield sse_event(
                {
                    "type": "usage",
                    "input": usage["input_tokens"],
                    "output": usage["output_tokens"],
                    "cost_usd": usage["cost_usd"],
                    "estimated": usage["estimated"],
                }
            )
        yield sse_event(last_event)

    return StreamingResponse(events(), media_type="text/event-stream")
