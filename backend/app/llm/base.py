"""What every AI provider looks like to the rest of the backend."""

from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import Any, Literal, TypedDict

# The same problem has the same code for every provider, so the browser can explain it.
ERROR_CODES = {
    401: "invalid_key",
    402: "no_credit",
    403: "not_allowed",
    404: "model_not_found",
    429: "rate_limited",
}


@dataclass(frozen=True)
class Model:
    """A chat model that a key can use."""

    id: str
    name: str


class TokenChunk(TypedDict):
    """The next few letters of the answer."""

    type: Literal["token"]
    text: str


class UsageChunk(TypedDict):
    """How many tokens the provider counted."""

    type: Literal["usage"]
    input: int
    output: int


class DoneChunk(TypedDict):
    """The answer has ended."""

    type: Literal["done"]
    reason: Literal["finished", "cut_off", "refused"]
    # The provider's explanation, when it refused and gave one.
    message: str
    # Set only when a different model than the chosen one wrote the answer.
    answered_by: str | None


ChatChunk = TokenChunk | UsageChunk | DoneChunk


class ProviderError(Exception):
    """A provider refused a request or failed while answering it."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class LLMAdapter(ABC):
    """Talks to one provider and hides how its API differs from the others."""

    @abstractmethod
    async def list_models(self, api_key: str) -> list[Model]:
        """List the chat models this key can use. This also proves that the key works."""

    @abstractmethod
    async def stream(
        self, model: str, messages: list[dict[str, str]], api_key: str
    ) -> AsyncGenerator[ChatChunk, None]:
        """Send the conversation and return the answer piece by piece.

        Raises ProviderError straight away if the provider rejects the request,
        or later, from the returned generator, if it fails halfway.
        """


def to_provider_error(error: Any, api_key: str) -> ProviderError:
    """Turn an error from the openai or anthropic SDK into a ProviderError.

    Both SDKs give their errors the same attributes: `body` is what the provider
    replied, and `status_code` is missing when the error came inside a stream.
    """
    body = error.body
    # Gemini puts its error in a list, and most providers nest it under "error".
    if isinstance(body, list) and body:
        body = body[0]
    while isinstance(body, dict) and "error" in body:
        body = body["error"]

    details = body if isinstance(body, dict) else {}
    message = body if isinstance(body, str) else details.get("message")
    message = message if isinstance(message, str) else ""
    text = message.lower()

    status = getattr(error, "status_code", None) or details.get("code")
    if status in (400, 403) and "api key" in text:
        status = 401  # Gemini and Grok answer a wrong key this way.
    elif details.get("code") == "insufficient_quota" or (
        status in (400, 403) and "credit" in text
    ):
        status = 402  # No money left, which providers report in several ways.

    code = ERROR_CODES.get(status)
    if code is None:
        is_bad_request = isinstance(status, int) and 400 <= status < 500
        code = "bad_request" if is_bad_request else "provider_error"

    # Providers mask the key when they repeat it. Do it here too, to be certain.
    return ProviderError(code, message.replace(api_key, "your key")[:500])
