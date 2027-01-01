"""What an answer costs. The sums were worked out by hand, with the prices in helpers.py."""

import json
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.llm.base import Attempt
from app.llm.registry import OPENAI_COMPATIBLE
from app.usage import prices
from app.usage.prices import cost_of, count_usage, find_price, price_list

NOON = datetime(2026, 12, 31, 12, tzinfo=UTC)


def test_the_cache_has_its_own_prices():
    attempt = Attempt(
        "claude-opus-5-6",
        input_tokens=43_000,
        cached_tokens=40_000,
        cache_write_tokens=2_000,
        output_tokens=500,
    )

    #  1,000 new tokens     x  $4.00 =  4,000
    # 40,000 from the cache x  $0.20 =  8,000
    #  2,000 into the cache x  $5.00 = 10,000
    #    500 written        x $20.00 = 10,000
    # That makes 32,000. The prices are for a million tokens, so it costs $0.032.
    assert cost_of("anthropic", attempt, NOON) == Decimal("0.032")


def test_a_long_prompt_has_higher_prices():
    attempt = Attempt(
        "gpt-6-luna", input_tokens=300_000, cached_tokens=100_000, output_tokens=1_000
    )

    # 200,000 new tokens     x $0.20 = 40,000
    # 100,000 from the cache x $0.02 =  2,000
    #   1,000 written        x $0.75 =    750
    # That makes 42,750. The prices are for a million tokens, so it costs $0.04275.
    assert cost_of("openai", attempt, NOON) == Decimal("0.04275")


def test_the_higher_prices_begin_after_the_limit():
    at_the_limit = Attempt("gpt-6-luna", input_tokens=272_000, output_tokens=0)
    above_it = Attempt("gpt-6-luna", input_tokens=272_001, output_tokens=0)

    assert cost_of("openai", at_the_limit, NOON) == Decimal("0.0272")
    assert cost_of("openai", above_it, NOON) == Decimal("0.0544002")


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        # 1,000 new tokens x $0.15 + 1,000 from the cache x $0.003 + 500 written x $0.60 = 453.
        # The prices are for a million tokens, so it costs $0.000453, or double.
        pytest.param("2026-12-31T12:00Z", "0.000453", id="Thursday evening in China"),
        pytest.param("2026-12-31T02:30Z", "0.000906", id="Thursday morning"),
        pytest.param("2026-12-31T04:00Z", "0.000453", id="Thursday at lunchtime"),
        pytest.param("2026-12-31T09:59Z", "0.000906", id="Thursday afternoon"),
        pytest.param("2027-01-02T02:30Z", "0.000453", id="Saturday morning"),
    ],
)
def test_deepseek_costs_double_at_peak_hours(moment, expected):
    attempt = Attempt("deepseek-flash", input_tokens=2_000, cached_tokens=1_000, output_tokens=500)
    # The same moment on a clock in India. It must not matter.
    moment = datetime.fromisoformat(moment).astimezone(timezone(timedelta(hours=5, minutes=30)))

    assert cost_of("deepseek", attempt, moment) == Decimal(expected)


def test_a_provider_knows_the_exact_cost_better():
    attempt = Attempt("gpt-6-luna", 1_000, 1_000, cost_usd=Decimal("0.5"))

    assert cost_of("openai", attempt, NOON) == Decimal("0.5")


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("claude-opus-5-6", Decimal("0.004")),
        ("claude-opus-5-6-20261201", Decimal("0.004")),
        ("claude-opus-5-6-2026-12-01", Decimal("0.004")),
        ("claude-opus-5-6-fast", None),
        ("claude-opus-5", None),
    ],
)
def test_only_a_date_may_be_missing_in_the_price_list(model, expected):
    assert cost_of("anthropic", Attempt(model, 1_000, 0), NOON) == expected


def test_one_unknown_price_makes_the_whole_cost_unknown():
    attempts = [Attempt("claude-opus-5-6", 1_000, 10), Attempt("claude-new", 1_000, 200)]

    assert count_usage("anthropic", "claude-opus-5-6", [], "", attempts) == {
        "input_tokens": 2_000,
        "cached_tokens": 0,
        "output_tokens": 210,
        "cost_usd": None,
        "estimated": False,
    }


def read_real_prices() -> dict[str, Any]:
    """The other tests have a list of their own. This is the one that the app really uses."""
    path = Path(prices.__file__).with_name("prices.json")
    return json.loads(path.read_text("utf-8"))["usd_per_million_tokens"]


def test_the_price_list_is_complete():
    companies = read_real_prices()

    # OpenRouter tells the exact cost of every answer.
    assert {*companies, "openrouter"} == {*OPENAI_COMPATIBLE, "anthropic"}
    for models in companies.values():
        for price in models.values():
            for part in (price, *price.get("long_prompts", [])):
                assert part["input"] >= 0 and part["output"] >= 0


def test_a_model_with_two_names(monkeypatch):
    """Google's list of models calls it gemini-4-helium, its documentation gemini-helium."""
    monkeypatch.setitem(price_list, "usd_per_million_tokens", read_real_prices())

    price = find_price("gemini", "gemini-4-helium")

    assert price is not None
    assert price == find_price("gemini", "gemini-helium")
