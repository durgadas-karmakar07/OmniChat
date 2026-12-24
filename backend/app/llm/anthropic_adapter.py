"""Adapter for Claude, whose API has its own format."""

from collections.abc import AsyncGenerator

import anthropic
from anthropic import AsyncAnthropic, AsyncStream
from anthropic.types.beta import BetaRawMessageStreamEvent

from app.llm.base import ChatChunk, LLMAdapter, Model, to_provider_error

# Claude needs a limit for the length of an answer. Every current model allows this much.
MAX_ANSWER_TOKENS = 64_000


class AnthropicAdapter(LLMAdapter):
    """Talks to Claude through Anthropic's own SDK."""

    def __init__(self, base_url: str = "https://api.anthropic.com") -> None:
        self._base_url = base_url

    def _client(self, api_key: str) -> AsyncAnthropic:
        return AsyncAnthropic(api_key=api_key, base_url=self._base_url)

    async def list_models(self, api_key: str) -> list[Model]:
        async with self._client(api_key) as client:
            try:
                return [
                    Model(id=model.id, name=model.display_name)
                    async for model in client.models.list(limit=100)
                ]
            except anthropic.APIError as error:
                raise to_provider_error(error, api_key) from None

    async def stream(
        self, model: str, messages: list[dict[str, str]], api_key: str
    ) -> AsyncGenerator[ChatChunk, None]:
        # Claude takes system messages separately from the conversation.
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        conversation = [m for m in messages if m["role"] != "system"]

        client = self._client(api_key)
        try:
            # This waits until Claude accepts the request, not until it answers.
            response = await client.beta.messages.create(
                model=model,
                max_tokens=MAX_ANSWER_TOKENS,
                system=system or anthropic.omit,
                messages=conversation,
                stream=True,
                # When a safety check declines a question, Anthropic may let another
                # Claude model answer it. Without this the answer would just stop.
                fallbacks="default",
                betas=["server-side-fallback-2026-07-01"],
            )
        except anthropic.APIError as error:
            await client.close()
            raise to_provider_error(error, api_key) from None

        return self._read(client, response, api_key)

    async def _read(
        self,
        client: AsyncAnthropic,
        response: AsyncStream[BetaRawMessageStreamEvent],
        api_key: str,
    ) -> AsyncGenerator[ChatChunk, None]:
        """Translate Claude's events into our chunks."""
        input_tokens = 0
        done: ChatChunk = {"type": "done", "reason": "finished", "message": "", "answered_by": None}
        try:
            async for event in response:
                if event.type == "message_start":
                    input_tokens = event.message.usage.input_tokens
                elif event.type == "content_block_delta" and event.delta.type == "text_delta":
                    yield {"type": "token", "text": event.delta.text}
                elif event.type == "message_delta":
                    yield {
                        "type": "usage",
                        "input": event.usage.input_tokens or input_tokens,
                        "output": event.usage.output_tokens,
                    }
                    done = _done_chunk(event)
        except anthropic.APIError as error:
            raise to_provider_error(error, api_key) from None
        finally:
            await client.close()

        yield done


def _done_chunk(event: anthropic.types.beta.BetaRawMessageDeltaEvent) -> ChatChunk:
    """Work out from Claude's last event how the answer ended."""
    reason = event.delta.stop_reason
    if reason == "refusal":
        details = event.delta.stop_details
        explanation = getattr(details, "explanation", None) or ""
        return {"type": "done", "reason": "refused", "message": explanation, "answered_by": None}

    # Each model that worked on the answer has an entry here. A fallback entry
    # means that another model took over from the chosen one.
    answered_by = None
    for attempt in event.usage.iterations or []:
        if attempt.type == "fallback_message":
            answered_by = attempt.model

    ran_out_of_room = reason in ("max_tokens", "model_context_window_exceeded")
    return {
        "type": "done",
        "reason": "cut_off" if ran_out_of_room else "finished",
        "message": "",
        "answered_by": answered_by,
    }
