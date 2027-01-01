"""The providers OmniChat can talk to.

Every address is fixed here on purpose. If the browser could choose one, it
could make this server send a key, or any other request, to the wrong place.
"""

from functools import cache
from typing import Any, Literal

from fastapi.concurrency import run_in_threadpool

from app.llm.base import LLMAdapter

ProviderId = Literal[
    "anthropic", "openai", "gemini", "groq", "mistral", "deepseek", "grok", "openrouter"
]

# The providers that accept requests in the OpenAI format, which is all except Claude.
# OpenAICompatAdapter explains the settings.
OPENAI_COMPATIBLE: dict[ProviderId, dict[str, Any]] = {
    "openai": {
        "base_url": "https://api.openai.com/v1",
        # The "-pro" and Codex models chat only through another OpenAI endpoint.
        "not_chat": "-pro|audio|babbage|codex|computer-use|dall-e|davinci|deep-research|embedding"
        "|image|instruct|live|moderation|realtime|sora|transcribe|tts|whisper",
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "not_chat": "antigravity|aqa|audio|banana|computer-use|decision|deep-research|embedding"
        "|genie|image|live|lyria|omni|robotics|transcribe|tts|veo",
        "limits_in_headers": False,
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "not_chat": "guard|orpheus|tts|whisper",
        "requests_per": "day",
        "most_photos": 3,
    },
    "mistral": {
        "base_url": "https://api.mistral.ai/v1",
        "asks_for_usage": False,
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com",
    },
    "grok": {
        "base_url": "https://api.grok.com/v1",
        "models_path": "/language-models",
        "not_chat": "multi-agent",
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "key_check_path": "/key",
    },
}


@cache
def load_adapter(provider: ProviderId) -> LLMAdapter:
    """Create the adapter of a provider, once.

    The imports are in here because they bring in the providers' SDKs, which are slow to
    load, Claude's most of all. The server starts without them, and nobody waits for an
    SDK that their provider does not use.
    """
    if provider == "anthropic":
        from app.llm.anthropic_adapter import AnthropicAdapter

        return AnthropicAdapter()

    from app.llm.openai_compat import OpenAICompatAdapter

    return OpenAICompatAdapter(**OPENAI_COMPATIBLE[provider])


async def get_adapter(provider: ProviderId) -> LLMAdapter:
    """Find the adapter that talks to this provider."""
    # In a thread, so that other people's answers keep flowing while an SDK loads.
    return await run_in_threadpool(load_adapter, provider)
