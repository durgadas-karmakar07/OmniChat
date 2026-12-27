"""Streaming chat endpoint."""

import json
from collections.abc import AsyncIterator, Mapping
from contextlib import aclosing
from typing import Annotated, Any

from fastapi import APIRouter, Header
from fastapi.responses import StreamingResponse

from app.llm.base import ProviderError
from app.llm.registry import get_adapter
from app.schemas.chat import ChatRequest

router = APIRouter(prefix="/api/chat", tags=["chat"])


def sse_event(payload: Mapping[str, Any]) -> str:
    """Format one Server-Sent Event: a data line followed by a blank line."""
    return f"data: {json.dumps(payload)}\n\n"


@router.post("/stream")
async def chat_stream(
    request: ChatRequest,
    x_provider_key: Annotated[str, Header(min_length=1)],
) -> StreamingResponse:
    """Stream an answer from the chosen provider as Server-Sent Events."""
    adapter = await get_adapter(request.provider)
    # This waits until the provider accepts the question, so an error such as an
    # invalid key can still be sent with a proper HTTP status code.
    chunks = await adapter.stream(
        model=request.model,
        messages=[message.model_dump() for message in request.messages],
        api_key=x_provider_key,
    )

    async def events() -> AsyncIterator[str]:
        # From here on, status 200 has already been sent. An error can only reach
        # the browser as an event inside the stream.
        try:
            async with aclosing(chunks):
                async for chunk in chunks:
                    yield sse_event(chunk)
        except ProviderError as error:
            yield sse_event({"type": "error", "code": error.code, "message": error.message})

    return StreamingResponse(events(), media_type="text/event-stream")
