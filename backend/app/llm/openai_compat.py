"""Adapter for every provider that accepts requests in the OpenAI format."""

import re
from collections.abc import AsyncGenerator
from decimal import Decimal
from typing import Any
from urllib.parse import urljoin

import openai
from openai import AsyncOpenAI, AsyncStream
from openai.types.chat import ChatCompletionChunk

from app.core.jpeg import to_data_url
from app.llm.base import (
    Attempt,
    ChatChunk,
    LLMAdapter,
    Message,
    Model,
    ProviderError,
    check_key,
    headers_of,
    let_go_of_photos,
    skip_long_wait,
    to_provider_error,
    write_body,
)
from app.usage.limits import Limit, Period, read_headers
from app.usage.numbers import to_fields, to_list, to_money, to_tokens


class OpenAICompatAdapter(LLMAdapter):
    """One class for many providers, which differ only in these settings.

    base_url: where the provider's API lives.
    models_path: where it lists its models.
    key_check_path: an address that needs a valid key, for a provider whose
        model list is open to everyone and so proves nothing about the key.
    not_chat: words found in the ids of models that cannot answer a chat message.
    asks_for_usage: False for a provider that counts tokens without being asked
        and does not know the option for it.
    limits_in_headers: False for a provider that tells its limits only in an error. Headers
        that look like limits would mean something else there.
    requests_per: the time that its limit on requests is for, if it says so in its docs.
    most_photos: how many photos one request may hold, if it is less than usual.
    """

    def __init__(
        self,
        base_url: str,
        *,
        models_path: str = "/models",
        key_check_path: str | None = None,
        not_chat: str | None = None,
        asks_for_usage: bool = True,
        limits_in_headers: bool = True,
        requests_per: Period | None = None,
        most_photos: int = LLMAdapter.most_photos,
    ) -> None:
        self._base_url = base_url
        self._models_path = models_path
        self._key_check_path = key_check_path
        self._not_chat = re.compile(not_chat) if not_chat else None
        self._asks_for_usage = asks_for_usage
        self._limits_in_headers = limits_in_headers
        self._requests_per = requests_per
        self.most_photos = most_photos

    def _client(self, api_key: str) -> AsyncOpenAI:
        check_key(api_key)
        return AsyncOpenAI(
            api_key=api_key,
            base_url=self._base_url,
            http_client=openai.DefaultAsyncHttpxClient(event_hooks={"response": [skip_long_wait]}),
        )

    async def get(self, path: str, api_key: str) -> dict[str, Any]:
        """Read another part of the provider's API, such as how much money is left."""
        async with self._client(api_key) as client:
            return await _get(client, path, api_key)

    async def list_models(self, api_key: str) -> list[Model]:
        entries: list[dict[str, Any]] = []
        async with self._client(api_key) as client:
            if self._key_check_path:
                await _get(client, self._key_check_path, api_key)

            path: str | None = self._models_path
            while path:
                page = await _get(client, path, api_key)
                entries += page.get("data") or page.get("models") or []
                # A provider with hundreds of models sends them in pages.
                next_page = (page.get("links") or {}).get("next")
                path = urljoin(self._base_url, next_page) if next_page else None

        ids = {entry["id"] for entry in entries}
        entries = [entry for entry in entries if self._can_chat(entry) and not _is_copy(entry, ids)]
        entries.sort(key=lambda entry: entry.get("created") or 0, reverse=True)

        return [
            Model(
                # Gemini writes its ids as "models/gemini-x".
                id=entry["id"].removeprefix("models/"),
                # Not every provider gives names. "openai/gpt-x" is then shown as "gpt-x".
                name=entry.get("display_name") or entry.get("name") or entry["id"].split("/")[-1],
                sees_photos=_read_sight(entry),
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
        self, model: str, messages: list[Message], api_key: str
    ) -> AsyncGenerator[ChatChunk, None]:
        options = {"stream_options": {"include_usage": True}} if self._asks_for_usage else {}
        client = self._client(api_key)
        body = write_body(
            {
                "model": model,
                "stream": True,
                "messages": list(map(_to_openai, messages)),
                **options,
            }
        )
        let_go_of_photos(messages)
        try:
            # This waits until the provider accepts the request, not until it answers.
            response = await client.post(
                "/chat/completions",
                content=body,
                cast_to=ChatCompletionChunk,
                stream=True,
                stream_cls=AsyncStream[ChatCompletionChunk],
            )
        except openai.APIError as error:
            await client.close()
            limits = self._read_limits(error)
            raise to_provider_error(error, api_key, limits) from None

        return self._read(client, response, model, api_key)

    def _read_limits(self, reply: Any) -> list[Limit]:
        if not self._limits_in_headers:
            return []
        return read_headers(headers_of(reply), self._requests_per)

    async def _read(
        self,
        client: AsyncOpenAI,
        response: AsyncStream[ChatCompletionChunk],
        model: str,
        api_key: str,
    ) -> AsyncGenerator[ChatChunk, None]:
        """Translate the provider's chunks into ours."""
        usage = None
        finish_reason = None
        try:
            if limits := self._read_limits(response):
                yield {"type": "limits", "limits": limits}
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

        if attempt := _read_usage(model, usage):
            yield {"type": "usage", "attempts": [attempt]}
        reasons = {"length": "cut_off", "content_filter": "refused"}
        yield {
            "type": "done",
            "reason": reasons.get(finish_reason, "finished"),
            "message": "",
            "answered_by": None,
        }


def _to_openai(message: Message) -> dict[str, Any]:
    """Write a message in the OpenAI format. OpenRouter recommends to put the photos last."""
    if not message.get("photos"):
        # Some models do not take anything but a simple text.
        return {"role": message["role"], "content": message["content"]}
    parts: list[dict[str, Any]] = [
        {"type": "image_url", "image_url": {"url": to_data_url(photo)}}
        for photo in message["photos"]
    ]
    if message["content"]:
        parts.insert(0, {"type": "text", "text": message["content"]})
    return {"role": message["role"], "content": parts}


def _read_sight(entry: dict[str, Any]) -> bool | None:
    """Read whether a provider says that a model can look at photos. Most do not say it."""
    for holder in (entry, to_fields(entry.get("architecture"))):
        # Grok and OpenRouter list what a model can read.
        if kinds := to_list(holder.get("input_modalities")):
            return "image" in kinds
    # Mistral lists what a model can do.
    sees = to_fields(entry.get("capabilities")).get("vision")
    return sees if isinstance(sees, bool) else None


async def _get(client: AsyncOpenAI, path: str, api_key: str) -> dict[str, Any]:
    """Read something other than an answer from a provider. It has to be a JSON object."""
    try:
        reply = await client.get(path, cast_to=object)
    except openai.APIError as error:
        raise to_provider_error(error, api_key) from None
    except ValueError:
        reply = None  # It should have been JSON, but it is broken.
    if not isinstance(reply, dict):
        raise ProviderError("provider_error", "")
    return reply


def _read_usage(model: str, usage: Any) -> Attempt | None:
    """Translate what the provider counted. None if it did not, or if it makes no sense."""
    numbers = to_fields(usage)
    read = to_tokens(numbers.get("prompt_tokens"))
    written = to_tokens(numbers.get("completion_tokens"))
    # There is no question without tokens, so zero means that the provider does not know.
    if not read or written is None:
        return None

    details = to_fields(numbers.get("prompt_tokens_details"))
    cached = min(to_tokens(details.get("cached_tokens")) or 0, read)
    cache_write = min(to_tokens(details.get("cache_write_tokens")) or 0, read - cached)
    return Attempt(
        model,
        input_tokens=read,
        # Gemini counts its thinking only in the total, and bills it like the answer.
        output_tokens=max(written, (to_tokens(numbers.get("total_tokens")) or 0) - read),
        cached_tokens=cached,
        cache_write_tokens=cache_write,
        cost_usd=_read_cost(numbers),
    )


def _read_cost(usage: dict[str, Any]) -> Decimal | None:
    """Find the exact cost in US dollars, which only Grok and OpenRouter tell."""
    ticks = to_money(usage.get("cost_in_usd_ticks"))
    if ticks is not None:
        return ticks / 10_000_000_000

    cost = to_money(usage.get("cost"))
    if cost is None or usage.get("is_byok") is not True:
        return cost
    # OpenRouter used a key that the user has at the company behind it. That one bills as well.
    other_bill = to_money(to_fields(usage.get("cost_details")).get("upstream_inference_cost"))
    return None if other_bill is None else cost + other_bill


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
    return any(alias.endswith("-latest") and alias in ids for alias in entry.get("aliases") or [])
