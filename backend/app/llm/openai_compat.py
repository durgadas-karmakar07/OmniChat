"""Adapter for every provider that accepts requests in the OpenAI format."""

import re
from collections.abc import AsyncGenerator
from typing import Any
from urllib.parse import urljoin

import openai
from openai import AsyncOpenAI, AsyncStream
from openai.types.chat import ChatCompletionChunk

from app.llm.base import ChatChunk, LLMAdapter, Model, to_provider_error


class OpenAICompatAdapter(LLMAdapter):
    """One class for many providers, which differ only in these settings.

    base_url: where the provider's API lives.
    models_path: where it lists its models.
    key_check_path: an address that needs a valid key, for a provider whose
        model list is open to everyone and so proves nothing about the key.
    not_chat: words found in the ids of models that cannot answer a chat message.
    asks_for_usage: False for a provider that counts tokens without being asked
        and does not know the option for it.
    """

    def __init__(
        self,
        base_url: str,
        *,
        models_path: str = "/models",
        key_check_path: str | None = None,
        not_chat: str | None = None,
        asks_for_usage: bool = True,
    ) -> None:
        self._base_url = base_url
        self._models_path = models_path
        self._key_check_path = key_check_path
        self._not_chat = re.compile(not_chat) if not_chat else None
        self._asks_for_usage = asks_for_usage

    def _client(self, api_key: str) -> AsyncOpenAI:
        return AsyncOpenAI(api_key=api_key, base_url=self._base_url)

    async def list_models(self, api_key: str) -> list[Model]:
        entries: list[dict[str, Any]] = []
        async with self._client(api_key) as client:
            try:
                if self._key_check_path:
                    await client.get(self._key_check_path, cast_to=object)

                path: str | None = self._models_path
                while path:
                    page: Any = await client.get(path, cast_to=object)
                    entries += page.get("data") or page.get("models") or []
                    # A provider with hundreds of models sends them in pages.
                    next_page = (page.get("links") or {}).get("next")
                    path = urljoin(self._base_url, next_page) if next_page else None
            except openai.APIError as error:
                raise to_provider_error(error, api_key) from None

        ids = {entry["id"] for entry in entries}
        entries = [entry for entry in entries if self._can_chat(entry) and not _is_copy(entry, ids)]
        entries.sort(key=lambda entry: entry.get("created") or 0, reverse=True)

        return [
            Model(
                # Gemini writes its ids as "models/gemini-x".
                id=entry["id"].removeprefix("models/"),
                # Not every provider gives names. "openai/gpt-x" is then shown as "gpt-x".
                name=entry.get("display_name") or entry.get("name") or entry["id"].split("/")[-1],
            )
            for entry in entries
        ]

    def _can_chat(self, entry: dict[str, Any]) -> bool:
        """Go by what the provider says about a model, or by its id if it says nothing."""
        if entry.get("active") is False:
            return False

        capabilities = entry.get("capabilities")
        if isinstance(capabilities, dict) and capabilities.get("completion_chat") is False:
            return False

        endpoints = entry.get("endpoints")
        if endpoints and not any(path.endswith("/chat/completions") for path in endpoints):
            return False

        return not (self._not_chat and self._not_chat.search(entry["id"]))

    async def stream(
        self, model: str, messages: list[dict[str, str]], api_key: str
    ) -> AsyncGenerator[ChatChunk, None]:
        options = {"stream_options": {"include_usage": True}} if self._asks_for_usage else {}
        client = self._client(api_key)
        try:
            # This waits until the provider accepts the request, not until it answers.
            response = await client.chat.completions.create(
                model=model, messages=messages, stream=True, **options
            )
        except openai.APIError as error:
            await client.close()
            raise to_provider_error(error, api_key) from None

        return self._read(client, response, api_key)

    async def _read(
        self, client: AsyncOpenAI, response: AsyncStream[ChatCompletionChunk], api_key: str
    ) -> AsyncGenerator[ChatChunk, None]:
        """Translate the provider's chunks into ours."""
        usage = None
        finish_reason = None
        try:
            async for chunk in response:
                usage = chunk.usage or usage
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                finish_reason = choice.finish_reason or finish_reason
                if choice.delta.content:
                    yield {"type": "token", "text": choice.delta.content}
        except openai.APIError as error:
            raise to_provider_error(error, api_key) from None
        finally:
            await client.close()

        if usage:
            yield {
                "type": "usage",
                "input": usage.prompt_tokens,
                "output": usage.completion_tokens,
            }
        reasons = {"length": "cut_off", "content_filter": "refused"}
        yield {
            "type": "done",
            "reason": reasons.get(finish_reason, "finished"),
            "message": "",
            "answered_by": None,
        }


def _is_copy(entry: dict[str, Any], ids: set[str]) -> bool:
    """Tell whether this is a dated copy of a model that is also listed without a date.

    OpenAI lists "gpt-x" and "gpt-x-2026-01-31", Mistral lists "x-latest" and
    "x-2601". Showing both would only make the list longer.
    """
    undated = re.sub(r"-\d{4}-\d{2}-\d{2}$", "", entry["id"])
    if undated != entry["id"]:
        return undated in ids

    if entry["id"].endswith("-latest"):
        return False
    return any(
        alias.endswith("-latest") and alias in ids for alias in entry.get("aliases") or []
    )
