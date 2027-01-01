"""Works out what an answer cost.

The prices are in prices.json, which scripts/update_prices.py writes. They are in US dollars per
million tokens.
"""

import json
import math
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.llm.base import Attempt, Message
from app.usage.numbers import MOST_TOKENS

# Every company counts photos in its own way. For the size that the website sends, most of them
# come to a number between 1,000 and 2,500.
TOKENS_PER_PHOTO = 1500

price_list = json.loads(
    Path(__file__).with_name("prices.json").read_text("utf-8"),
    # Money is counted with Decimals here, because they are exact.
    parse_float=Decimal,
    parse_int=Decimal,
)


def find_price(provider: str, model: str) -> dict[str, Any] | None:
    """Look a model up by its id, or else by its id without a date at the end, like -20260131.

    Models with similar names can have very different prices, so there is no guessing.
    """
    models = price_list["usd_per_million_tokens"].get(provider, {})
    return models.get(model) or models.get(without_date(model))


def without_date(model: str) -> str:
    return re.sub(r"-\d{4}-?\d\d-?\d\d$", "", model)


def find_sight(provider: str, model: str) -> bool | None:
    """Look up whether a model can look at photos. None if the list does not know it."""
    models = price_list["sees_photos"].get(provider, {})
    return models.get(model, models.get(without_date(model)))


def is_deepseek_peak(moment: datetime) -> bool:
    """Tell whether DeepSeek charges double, which it does while people work in China.

    It does not on Chinese public holidays, but those are not known here.
    """
    moment = moment.astimezone(UTC)
    return moment.weekday() < 5 and (1 <= moment.hour < 4 or 6 <= moment.hour < 10)


def cost_of(provider: str, attempt: Attempt, moment: datetime) -> Decimal | None:
    """Work out what a provider charges for an attempt, in US dollars. None if nobody knows."""
    if attempt.cost_usd is not None:
        return attempt.cost_usd

    price = find_price(provider, attempt.model)
    if price is None:
        return None
    for higher_price in price.get("long_prompts", []):
        if attempt.input_tokens > higher_price["over"]:
            # It counts for all tokens of the request, also for the first ones.
            price = higher_price

    new_tokens = attempt.input_tokens - attempt.cached_tokens - attempt.cache_write_tokens
    cost = (
        new_tokens * price["input"]
        + attempt.cached_tokens * price.get("cache_read", price["input"])
        + attempt.cache_write_tokens * price.get("cache_write", price["input"])
        + attempt.output_tokens * price["output"]
    ) / 1_000_000
    return cost * 2 if provider == "deepseek" and is_deepseek_peak(moment) else cost


def guess_tokens(text: str) -> int:
    """Guess how many tokens a text is. One for every four bytes is a common rule of thumb."""
    return math.ceil(len(text.encode("utf-8", "replace")) / 4)


def count_usage(
    provider: str,
    model: str,
    messages: Sequence[Message],
    text: str,
    attempts: Sequence[Attempt] | None,
) -> dict[str, Any]:
    """Add up what an answer used and cost. The names are those of the columns in `usage`.

    attempts: what the provider counted. None if it never does, or if the answer ended too early
        for that. Then the tokens of the messages and of the text that came back are a guess.
    """
    estimated = (
        attempts is None or sum(a.input_tokens + a.output_tokens for a in attempts) > MOST_TOKENS
    )
    if estimated:
        conversation = "".join(message["content"] for message in messages)
        photos = sum(len(message.get("photos", ())) for message in messages)
        read = guess_tokens(conversation) + photos * TOKENS_PER_PHOTO
        attempts = [Attempt(model, read, guess_tokens(text))]

    costs = [cost_of(provider, attempt, datetime.now(UTC)) for attempt in attempts]
    return {
        "input_tokens": sum(attempt.input_tokens for attempt in attempts),
        "cached_tokens": sum(attempt.cached_tokens for attempt in attempts),
        "output_tokens": sum(attempt.output_tokens for attempt in attempts),
        "cost_usd": None if None in costs else sum(costs, Decimal()),
        "estimated": estimated,
    }
