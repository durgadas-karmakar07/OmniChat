"""Streaming chat endpoint."""

import json
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import aclosing
from datetime import UTC, datetime
from typing import Annotated, Any

from anyio import CancelScope
from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import StreamingResponse

from app.api.attachments import attachment_not_found, storage_full
from app.api.conversations import chat_not_found
from app.core.auth import CurrentUser
from app.db.attachments import AttachmentNotFound
from app.db.conversations import (
    ChatChanged,
    ChatFull,
    EmptyQuestion,
    StorageFull,
    save_answer,
    save_question,
)
from app.db.session import SessionDep
from app.llm.base import Attempt, ProviderError
from app.llm.messages import choose_contents, to_messages
from app.llm.registry import get_adapter
from app.llm.sight import blames_photos, sees_photos
from app.schemas.chat import LONGEST_QUESTION, ChatRequest
from app.usage.limits import Limit
from app.usage.prices import count_usage

router = APIRouter(prefix="/api/chat", tags=["chat"])


def sse_event(payload: Mapping[str, Any]) -> str:
    """Format one Server-Sent Event: a data line followed by a blank line."""
    # Amounts of money are Decimals, which JSON does not know.
    return f"data: {json.dumps(payload, default=float)}\n\n"


@router.post("/stream")
async def chat_stream(
    request: ChatRequest,
    user: CurrentUser,
    session: SessionDep,
    x_provider_key: Annotated[str, Header(min_length=1)],
) -> StreamingResponse:
    """Save a question, and stream the answer from the chosen provider as Server-Sent Events."""
    if len(request.question) > LONGEST_QUESTION:
        raise HTTPException(
            413, {"code": "question_too_long", "message": "This question is too long."}
        )
    adapter = await get_adapter(request.provider)
    try:
        saved = await save_question(session, user, request)
    except AttachmentNotFound:
        raise attachment_not_found() from None
    except EmptyQuestion:
        raise HTTPException(
            422, {"code": "bad_request", "message": "There is no question."}
        ) from None
    except ChatChanged:
        raise HTTPException(
            409, {"code": "chat_changed", "message": "This chat was continued somewhere else."}
        ) from None
    except ChatFull:
        raise HTTPException(
            413, {"code": "chat_full", "message": "This chat is full. Start a new one."}
        ) from None
    except StorageFull:
        raise storage_full() from None
    if saved is None:
        raise chat_not_found()
    answer_id, question, earlier = saved

    sees = sees_photos(request.provider, request.model)
    question_ids = [*(turn.id for turn in earlier), request.question_id]
    attachments, contents = await choose_contents(
        session, user, question_ids, sees, adapter.most_photos
    )
    # This gives the connection back before the long wait for the provider.
    await session.commit()
    messages = to_messages(earlier, request.question_id, question, attachments, contents)
    # The adapter lets go of the photos in the messages. Nothing else may hold them until the end.
    del contents

    try:
        # A model that can't see only hears that there were photos earlier in the chat. But if
        # the question itself is about a photo, its answer would be of no use.
        added = attachments.get(request.question_id, ())
        if sees is False and any(row.kind == "photo" for row in added):
            raise ProviderError("no_photos", "This model can't look at photos.")
        # This waits until the provider accepts the question, so an error such as an
        # invalid key can still be sent with a proper HTTP status code.
        chunks = await adapter.stream(
            model=request.model,
            messages=messages,
            api_key=x_provider_key,
        )
    except ProviderError as error:
        has_photos = any(message.get("photos") for message in messages)
        if sees is None and has_photos and blames_photos(error):
            error = ProviderError("no_photos", error.message, error.limits)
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
        raise error from None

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
