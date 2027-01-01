"""Adapter for Claude, whose API has its own format."""

import base64
import re
from collections.abc import AsyncGenerator
from typing import Any

import anthropic
from anthropic import AsyncAnthropic, AsyncStream
from anthropic.types.beta import BetaMessage, BetaRawMessageDeltaEvent, BetaRawMessageStreamEvent

from app.llm.base import (
    Attempt,
    ChatChunk,
    LLMAdapter,
    Message,
    Model,
    ProviderError,
    check_key,
    headers_of,
    hide_key,
    let_go_of_photos,
    skip_long_wait,
    to_provider_error,
    write_body,
)
from app.usage.limits import read_claude_headers
from app.usage.numbers import to_fields, to_list, to_tokens

# Claude needs a limit for the length of an answer. Every current model allows this much.
MAX_ANSWER_TOKENS = 64_000

# A question is free if a model declines it before writing anything, except for these topics.
BILLED_TOPICS = ("bio", "frontier_llm", "reasoning_extraction")

# What the id of a model looks like. Claude names the models that worked on an answer.
MODEL_ID = re.compile(r"[\w.:/@-]{1,200}", re.ASCII)


class AnthropicAdapter(LLMAdapter):
    """Talks to Claude through Anthropic's own SDK."""

    def __init__(self, base_url: str = "https://api.anthropic.com") -> None:
        self._base_url = base_url

    def _client(self, api_key: str) -> AsyncAnthropic:
        check_key(api_key)
        return AsyncAnthropic(
            api_key=api_key,
            base_url=self._base_url,
            http_client=anthropic.DefaultAsyncHttpxClient(
                event_hooks={"response": [skip_long_wait]}
            ),
        )

    async def list_models(self, api_key: str) -> list[Model]:
        async with self._client(api_key) as client:
            try:
                return [
                    Model(id=model.id, name=model.display_name, sees_photos=_read_sight(model))
                    async for model in client.models.list(limit=100)
                ]
            except anthropic.APIError as error:
                raise to_provider_error(error, api_key) from None
            except (AttributeError, TypeError, ValueError):
                # It should have been a list of models, but it is broken.
                raise ProviderError("provider_error", "") from None

    async def stream(
        self, model: str, messages: list[Message], api_key: str
    ) -> AsyncGenerator[ChatChunk, None]:
        # Claude takes system messages separately from the conversation.
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")

        client = self._client(api_key)
        body = write_body(
            {
                "max_tokens": MAX_ANSWER_TOKENS,
                "messages": [_to_claude(m) for m in messages if m["role"] != "system"],
                "model": model,
                # When a safety check declines a question, Anthropic may let another
                # Claude model answer it. Without this the answer would just stop.
                "fallbacks": "default",
                "stream": True,
                **({"system": system} if system else {}),
            }
        )
        let_go_of_photos(messages)
        try:
            # This waits until Claude accepts the request, not until it answers.
            response = await client.post(
                "/v1/messages",
                content=body,
                cast_to=BetaMessage,
                options={"headers": {"anthropic-beta": "server-side-fallback-2026-07-01"}},
                stream=True,
                stream_cls=AsyncStream[BetaRawMessageStreamEvent],
            )
        except anthropic.APIError as error:
            await client.close()
            limits = read_claude_headers(headers_of(error))
            raise to_provider_error(error, api_key, limits) from None

        return self._read(client, response, model, api_key)

    async def _read(
        self,
        client: AsyncAnthropic,
        response: AsyncStream[BetaRawMessageStreamEvent],
        model: str,
        api_key: str,
    ) -> AsyncGenerator[ChatChunk, None]:
        """Translate Claude's events into our chunks."""
        usage: dict[str, Any] = {}
        # What the question was about, for every model that declined it and called the next one.
        topics: list[str | None] = []
        done: ChatChunk = {"type": "done", "reason": "finished", "message": "", "answered_by": None}
        try:
            if limits := read_claude_headers(headers_of(response)):
                yield {"type": "limits", "limits": limits}
            async for event in response:
                if event.type == "message_start":
                    usage = to_fields(getattr(event.message, "usage", None))
                elif event.type == "content_block_start" and event.content_block.type == "fallback":
                    trigger = to_fields(getattr(event.content_block, "trigger", None))
                    topics.append(trigger.get("category"))
                elif event.type == "content_block_delta" and event.delta.type == "text_delta":
                    yield {"type": "token", "text": event.delta.text}
                elif event.type == "message_delta":
                    # The final numbers. What is missing here is as it was at the start.
                    final = to_fields(getattr(event, "usage", None))
                    usage |= {name: value for name, value in final.items() if value is not None}
                    work = _list_work(usage, model, api_key)
                    attempts = _billed_attempts(work, topics, event)
                    if attempts is not None:
                        yield {"type": "usage", "attempts": attempts}
                    done = _done_chunk(work, event, model, api_key)
        except anthropic.APIError as error:
            raise to_provider_error(error, api_key) from None
        finally:
            await client.close()

        yield done


def _to_claude(message: Message) -> dict[str, Any]:
    """Write a message in Claude's format. It understands photos best if they come first."""
    if not message.get("photos"):
        return {"role": message["role"], "content": message["content"]}
    blocks: list[dict[str, Any]] = [
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/jpeg",
                "data": base64.b64encode(photo).decode(),
            },
        }
        for photo in message["photos"]
    ]
    # Claude refuses an empty text.
    if message["content"]:
        blocks.append({"type": "text", "text": message["content"]})
    return {"role": message["role"], "content": blocks}


def _read_sight(model: Any) -> bool | None:
    """Read whether Claude says that a model can look at photos."""
    capabilities = to_fields(getattr(model, "capabilities", None))
    sees = to_fields(capabilities.get("image_input")).get("supported")
    return sees if isinstance(sees, bool) else None


def _list_work(usage: dict[str, Any], chosen_model: str, api_key: str) -> list[dict[str, Any]]:
    """List the models that worked on the answer, one after the other, with their tokens."""
    work = [to_fields(entry) for entry in to_list(usage.get("iterations"))]
    work = [entry for entry in work if entry.get("type") in ("message", "fallback_message")]

    def name_of(entry: dict[str, Any]) -> str:
        name = entry.get("model")
        # This name is saved, so it must be a name and nothing else. It must not hold the key.
        is_name = isinstance(name, str) and MODEL_ID.fullmatch(name) and api_key not in name
        return name if is_name else chosen_model

    # Without such a list, the chosen model did everything.
    return [entry | {"model": name_of(entry)} for entry in work or [usage]]


def _billed_attempts(
    work: list[dict[str, Any]], topics: list[str | None], event: BetaRawMessageDeltaEvent
) -> list[Attempt] | None:
    """Leave out the work that is free. Returns None if the numbers make no sense."""
    if event.delta.stop_reason == "refusal":
        # The last model declined as well.
        topics = [*topics, getattr(event.delta.stop_details, "category", None)]

    attempts = []
    for number, entry in enumerate(work):
        new, written = to_tokens(entry.get("input_tokens")), to_tokens(entry.get("output_tokens"))
        if new is None or written is None:
            return None
        has_declined = number < len(topics)
        if has_declined and not written and topics[number] not in BILLED_TOPICS:
            continue
        # Claude does not count these two as input tokens, while all others do.
        cached = to_tokens(entry.get("cache_read_input_tokens")) or 0
        cache_write = to_tokens(entry.get("cache_creation_input_tokens")) or 0
        attempts.append(
            Attempt(
                entry["model"],
                input_tokens=new + cached + cache_write,
                output_tokens=written,
                cached_tokens=cached,
                cache_write_tokens=cache_write,
            )
        )
    return attempts


def _done_chunk(
    work: list[dict[str, Any]], event: BetaRawMessageDeltaEvent, chosen_model: str, api_key: str
) -> ChatChunk:
    """Work out from Claude's last event how the answer ended."""
    reason = event.delta.stop_reason
    if reason == "refusal":
        details = event.delta.stop_details
        explanation = hide_key(str(getattr(details, "explanation", None) or ""), api_key)
        return {"type": "done", "reason": "refused", "message": explanation, "answered_by": None}

    # A fallback entry means that another model took over from the chosen one.
    answered_by = None
    for entry in work:
        if entry.get("type") == "fallback_message" and entry["model"] != chosen_model:
            answered_by = entry["model"]

    ran_out_of_room = reason in ("max_tokens", "model_context_window_exceeded")
    return {
        "type": "done",
        "reason": "cut_off" if ran_out_of_room else "finished",
        "message": "",
        "answered_by": answered_by,
    }
