"""What every AI provider looks like to the rest of the backend."""

import json
import re
from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal, NotRequired, TypedDict

from app.core.text import repair
from app.usage.limits import Limit, is_not_included, read_refusal, tidy
from app.usage.numbers import to_number

# The same problem has the same code for every provider, so the browser can explain it.
ERROR_CODES = {
    401: "invalid_key",
    402: "no_credit",
    403: "not_allowed",
    404: "model_not_found",
    429: "rate_limited",
}

# After an error, the SDKs try again by themselves. They may wait this many seconds before that.
LONGEST_WAIT = 10

# A photo the way it is sent to a company. Words are never as long as this.
PHOTO_AS_TEXT = re.compile(r"(data:image/\w+;base64,)?[A-Za-z0-9+/]{100,}={0,2}")

# Writes JSON like the SDKs of OpenAI and Anthropic.
to_json = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":"))


@dataclass(frozen=True)
class Model:
    """A chat model that a key can use."""

    id: str
    name: str
    # Whether it can look at photos. None if nobody knows.
    sees_photos: bool | None = None


class Message(TypedDict):
    """One part of a conversation."""

    role: Literal["system", "user", "assistant"]
    content: str
    # JPEGs that belong to this question.
    photos: NotRequired[list[bytes]]


@dataclass(frozen=True)
class Attempt:
    """What a provider bills for one model that worked on an answer.

    Most answers have one attempt. Claude can hand a question over to another model, and may
    then bill both.
    """

    model: str
    # The whole conversation that the model read.
    input_tokens: int
    output_tokens: int
    # These parts of the input have their own prices: read from the provider's cache, and put into it.
    cached_tokens: int = 0
    cache_write_tokens: int = 0
    # Set only if the provider tells the exact cost.
    cost_usd: Decimal | None = None


class LimitsChunk(TypedDict):
    """How much of the model may still be used. Comes before the answer, if the provider says it."""

    type: Literal["limits"]
    limits: list[Limit]


class TokenChunk(TypedDict):
    """The next few letters of the answer."""

    type: Literal["token"]
    text: str


class UsageChunk(TypedDict):
    """What the provider bills. Comes at the end of the answer, if the provider says it."""

    type: Literal["usage"]
    attempts: list[Attempt]


class DoneChunk(TypedDict):
    """The answer has ended."""

    type: Literal["done"]
    reason: Literal["finished", "cut_off", "refused"]
    # The provider's explanation, when it refused and gave one.
    message: str
    # Set only when a different model than the chosen one wrote the answer.
    answered_by: str | None


ChatChunk = LimitsChunk | TokenChunk | UsageChunk | DoneChunk


class ProviderError(Exception):
    """A provider refused a request or failed while answering it."""

    def __init__(self, code: str, message: str, limits: Sequence[Limit] = ()) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        # How much may still be used, if the provider said it together with the error.
        self.limits = limits


class LLMAdapter(ABC):
    """Talks to one provider and hides how its API differs from the others."""

    # How many photos one request may hold. Above 20, Claude only takes smaller ones.
    most_photos = 20

    @abstractmethod
    async def list_models(self, api_key: str) -> list[Model]:
        """List the chat models this key can use. This also proves that the key works."""

    @abstractmethod
    async def stream(
        self, model: str, messages: list[Message], api_key: str
    ) -> AsyncGenerator[ChatChunk, None]:
        """Send the conversation and return the answer piece by piece.

        An adapter may empty the photos in `messages` as soon as it does not need them any more.

        Raises ProviderError straight away if the provider rejects the request,
        or later, from the returned generator, if it fails halfway.
        """


def check_key(api_key: str) -> None:
    """Refuse a key with letters such as ü. No company gives out such keys.

    A request could not even carry it: headers only hold plain letters, digits and signs.
    """
    if not api_key.isascii():
        raise ProviderError("invalid_key", "")


async def skip_long_wait(response: Any) -> None:
    """Report an error at once if the provider says that trying again only helps much later.

    The SDK of OpenAI would wait for up to two minutes, and the one of Anthropic for any time.
    The user would see nothing until then.
    """
    wait = to_number(response.headers.get("retry-after"))
    if wait is not None and wait > LONGEST_WAIT:
        # A provider can send this to ask an SDK not to try again.
        response.headers["x-should-retry"] = "false"


def write_body(fields: Mapping[str, Any]) -> bytes:
    """Write a request exactly as the SDKs do, but only once.

    They would keep the photos in two more forms until the answer has ended.
    """
    # Piece by piece, because a single letter that is not English makes a text up to four times
    # as large in memory, with all the photos in it.
    return b"".join([piece.encode() for piece in to_json.iterencode(fields)])


def let_go_of_photos(messages: list[Message]) -> None:
    """Free the memory of photos that have been written. Only their number is needed later."""
    for message in messages:
        if "photos" in message:
            message["photos"] = [b""] * len(message["photos"])


def headers_of(reply: Any) -> Mapping[str, str]:
    """Return the headers that came with an answer or an error. A lost connection has none."""
    response = getattr(reply, "response", None)
    return {} if response is None else response.headers


def hide_key(text: str, api_key: str) -> str:
    """Take the key and photos out of a text, and shorten it."""
    # Providers mask the key when they repeat it. Do it here too, to be certain.
    text = text.replace(api_key, "your key")
    # Some also repeat a photo that they can't read. Nobody can read it as text either.
    return PHOTO_AS_TEXT.sub("the photo", text)[:500]


def to_provider_error(error: Any, api_key: str, limits: Sequence[Limit] = ()) -> ProviderError:
    """Turn an error from the openai or anthropic SDK into a ProviderError.

    Both SDKs give their errors the same attributes: `body` is what the provider
    replied, and `status_code` is missing when the error came inside a stream.
    `limits` come from the headers of the reply. Its text can hold more.
    """
    body = error.body
    # Gemini puts its error in a list, and most providers nest it under "error".
    if isinstance(body, list) and body:
        body = body[0]
    while isinstance(body, dict) and "error" in body:
        body = body["error"]

    details = body if isinstance(body, dict) else {}
    message = body if isinstance(body, str) else details.get("message")
    message = repair(message) if isinstance(message, str) else ""
    text = message.lower()

    status = getattr(error, "status_code", None) or details.get("code")
    if status in (400, 403) and "api key" in text:
        status = 401  # Gemini and Grok answer a wrong key this way.
    elif details.get("code") == "insufficient_quota" or (status in (400, 403) and "credit" in text):
        status = 402  # No money left, which providers report in several ways.
    elif status == 429 and is_not_included(details.get("details")):
        status = 404  # Gemini does not offer this model on its free tier.

    code = ERROR_CODES.get(status)
    if code is None:
        is_bad_request = isinstance(status, int) and 400 <= status < 500
        code = "bad_request" if is_bad_request else "provider_error"

    return ProviderError(
        code,
        hide_key(message, api_key),
        tidy([*limits, *read_refusal(message, details.get("details"))]),
    )
