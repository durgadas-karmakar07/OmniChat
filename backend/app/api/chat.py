"""Streaming chat endpoint."""

import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

import openai
from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import StreamingResponse
from openai import AsyncOpenAI

from app.schemas.chat import ChatRequest

router = APIRouter(prefix="/api/chat", tags=["chat"])

GROQ_BASE_URL = "https://api.groq.com/openai/v1"


def sse_event(payload: dict[str, Any]) -> str:
    """Format one Server-Sent Event: a data line followed by a blank line."""
    return f"data: {json.dumps(payload)}\n\n"


def provider_error_to_http(error: openai.APIError) -> HTTPException:
    """Translate a provider error into a clean HTTP error without exposing details."""
    if isinstance(error, openai.AuthenticationError):
        return HTTPException(status_code=401, detail={"code": "invalid_key"})
    if isinstance(error, openai.NotFoundError):
        return HTTPException(status_code=400, detail={"code": "model_not_found"})
    if isinstance(error, openai.RateLimitError):
        return HTTPException(status_code=429, detail={"code": "rate_limited"})
    if isinstance(error, openai.BadRequestError):
        return HTTPException(status_code=400, detail={"code": "bad_request"})
    return HTTPException(status_code=502, detail={"code": "provider_error"})


@router.post("/stream")
async def chat_stream(
    request: ChatRequest,
    x_provider_key: Annotated[str, Header(min_length=1)],
) -> StreamingResponse:
    """Stream a chat completion from Groq as Server-Sent Events."""
    client = AsyncOpenAI(api_key=x_provider_key, base_url=GROQ_BASE_URL)

    try:
        # Open the stream before returning, so errors such as an invalid key
        # can still be sent as a proper HTTP status code.
        stream = await client.chat.completions.create(
            model=request.model,
            messages=[message.model_dump() for message in request.messages],
            stream=True,
            stream_options={"include_usage": True},
        )
    except openai.APIError as error:
        await client.close()
        raise provider_error_to_http(error) from None

    async def events() -> AsyncIterator[str]:
        try:
            async for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield sse_event({"type": "token", "text": chunk.choices[0].delta.content})
                if chunk.usage:
                    yield sse_event(
                        {
                            "type": "usage",
                            "input": chunk.usage.prompt_tokens,
                            "output": chunk.usage.completion_tokens,
                        }
                    )
        except openai.APIError:
            # Status 200 has already been sent, so the error travels inside the stream.
            yield sse_event({"type": "error", "code": "provider_error"})
            return
        finally:
            await client.close()

        yield sse_event({"type": "done"})

    return StreamingResponse(events(), media_type="text/event-stream")
