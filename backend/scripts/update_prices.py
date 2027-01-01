"""Writes app/usage/prices.json: what every model costs, and which ones can look at photos.

Prices change, so run it now and then in the folder "backend":
    uv run python scripts/update_prices.py
They come from https://models.dev, a list that many people keep up to date together. Everyone may
use it under the MIT License. A saved copy of the list works as well:
    uv run python scripts/update_prices.py C:/Users/me/Downloads/api.json
Afterwards, "git diff" shows which prices have changed.
"""

import json
import ssl
import sys
import urllib.request
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import certifi

SOURCE = "https://models.dev/api.json"
RESULT = Path(__file__).parents[1] / "app" / "usage" / "prices.json"

# The companies as they are called in this app, and in the list. OpenRouter is not here, because
# it tells the exact cost of every answer.
COMPANIES = {
    "anthropic": "anthropic",
    "deepseek": "deepseek",
    "gemini": "google",
    "grok": "xai",
    "groq": "groq",
    "mistral": "mistral",
    "openai": "openai",
}

# OpenRouter says itself which models can look at photos, but only when it is asked for its list.
COMPANIES_WITH_PHOTOS = COMPANIES | {"openrouter": "openrouter"}

# Google's own list of models has a name that its documentation does not mention, and neither does
# the list of prices. Behind each such name is the one that has a price.
OTHER_NAMES = {"gemini": {"gemini-4-helium": "gemini-helium"}}


def read(source: str) -> tuple[dict[str, Any], date]:
    """Read the list from the web or from a file. Returns it with the day it is from."""
    if source.startswith("https://"):
        encryption = ssl.create_default_context(cafile=certifi.where())
        with urllib.request.urlopen(source, timeout=60, context=encryption) as response:
            return json.load(response), datetime.now(UTC).date()
    file = Path(source)
    saved = datetime.fromtimestamp(file.stat().st_mtime, UTC)
    return json.loads(file.read_text("utf-8")), saved.date()


def has_text_price(model: dict[str, Any]) -> bool:
    """Leave out models for pictures, speech or search. Those have a type or another output."""
    return "type" not in model and model["modalities"]["output"] == ["text"] and "cost" in model


def to_price(cost: dict[str, Any]) -> dict[str, Any]:
    """Keep what matters for text, in US dollars per million tokens."""
    kinds = ("input", "output", "cache_read", "cache_write")
    price = {kind: cost[kind] for kind in kinds if kind in cost}
    # Some models cost more when a prompt is longer than this many tokens.
    tiers = [
        {"over": tier["tier"]["size"], **to_price(tier)}
        for tier in cost.get("tiers", [])
        if tier["tier"]["type"] == "context"
    ]
    if tiers:
        price["long_prompts"] = sorted(tiers, key=lambda tier: tier["over"])
    return price


def writes_text(model: dict[str, Any]) -> bool:
    return "type" not in model and "text" in model["modalities"]["output"]


def add_other_names(lists: dict[str, dict[str, Any]]) -> None:
    for company, names in OTHER_NAMES.items():
        for other_name, name in names.items():
            lists[company].setdefault(other_name, lists[company][name])


def to_lines(lists: dict[str, dict[str, Any]]) -> str:
    """Write one line for each model, in a fixed order. A diff then only shows real changes."""
    companies = []
    for company, models in sorted(lists.items()):
        lines = [f'      "{model}": {json.dumps(value)}' for model, value in sorted(models.items())]
        companies.append(f'    "{company}": {{\n' + ",\n".join(lines) + "\n    }")
    return ",\n".join(companies)


def to_text(
    day: date, prices: dict[str, dict[str, Any]], sees_photos: dict[str, dict[str, bool]]
) -> str:
    return "\n".join(
        [
            "{",
            f'  "date": "{day}",',
            '  "source": "https://models.dev (MIT License)",',
            '  "usd_per_million_tokens": {',
            to_lines(prices),
            "  },",
            '  "sees_photos": {',
            to_lines(sees_photos),
            "  }",
            "}\n",
        ]
    )


if __name__ == "__main__":
    everything, day = read(sys.argv[1] if len(sys.argv) > 1 else SOURCE)
    prices = {
        company: {
            model["id"]: to_price(model["cost"])
            for model in everything[name]["models"].values()
            if has_text_price(model)
        }
        for company, name in COMPANIES.items()
    }
    sees_photos = {
        company: {
            model["id"]: "image" in model["modalities"]["input"]
            for model in everything[name]["models"].values()
            if writes_text(model)
        }
        for company, name in COMPANIES_WITH_PHOTOS.items()
    }
    add_other_names(prices)
    add_other_names(sees_photos)
    RESULT.write_text(to_text(day, prices, sees_photos), encoding="utf-8", newline="\n")
    print(f"Wrote the prices of {sum(map(len, prices.values()))} models.")
