"""The providers OmniChat can talk to.

Every address is fixed here on purpose. If the browser could choose one, it
could make this server send a key, or any other request, to the wrong place.
"""

from typing import Literal

from app.llm.anthropic_adapter import AnthropicAdapter
from app.llm.base import LLMAdapter
from app.llm.openai_compat import OpenAICompatAdapter

ProviderId = Literal[
    "anthropic", "openai", "gemini", "groq", "mistral", "deepseek", "grok", "openrouter"
]

ADAPTERS: dict[ProviderId, LLMAdapter] = {
    "anthropic": AnthropicAdapter(),
    "openai": OpenAICompatAdapter(
        "https://api.openai.com/v1",
        # The "-pro" and Codex models chat only through another OpenAI endpoint.
        not_chat="-pro|audio|babbage|codex|computer-use|dall-e|davinci|deep-research|embedding"
        "|image|instruct|live|moderation|realtime|sora|transcribe|tts|whisper",
    ),
    "gemini": OpenAICompatAdapter(
        "https://generativelanguage.googleapis.com/v1beta/openai/",
        not_chat="antigravity|aqa|audio|banana|computer-use|decision|deep-research|embedding"
        "|genie|image|live|lyria|omni|robotics|transcribe|tts|veo",
    ),
    "groq": OpenAICompatAdapter(
        "https://api.groq.com/openai/v1",
        not_chat="guard|orpheus|tts|whisper",
    ),
    "mistral": OpenAICompatAdapter(
        "https://api.mistral.ai/v1",
        asks_for_usage=False,
    ),
    "deepseek": OpenAICompatAdapter("https://api.deepseek.com"),
    "grok": OpenAICompatAdapter(
        "https://api.grok.com/v1",
        models_path="/language-models",
        not_chat="multi-agent",
    ),
    "openrouter": OpenAICompatAdapter(
        "https://openrouter.ai/api/v1",
        key_check_path="/key",
    ),
}


def get_adapter(provider: ProviderId) -> LLMAdapter:
    """Find the adapter that talks to this provider."""
    return ADAPTERS[provider]
