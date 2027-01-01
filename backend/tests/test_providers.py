"""The real adapters understand what companies send along with an answer.

A local server plays the companies. Its headers and numbers look like those in their docs.
"""

import asyncio
import base64
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import anthropic
import openai
import pytest
from fastapi import Request, Response
from fastapi.responses import JSONResponse

from app.api import chat
from app.llm.anthropic_adapter import _to_claude
from app.llm.openai_compat import _to_openai
from tests.helpers import JPEG, Browser, read_events, read_limits

KEY_TEXT = "test-key-0123456789"
KEY = {"X-Provider-Key": KEY_TEXT}

# How Gemini names a limit of its free tier. The number itself comes as "quotaValue".
REQUESTS_PER_DAY = {
    "quotaMetric": "generativelanguage.googleapis.com/generate_content_free_tier_requests",
    "quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier",
    "quotaDimensions": {"location": "global", "model": "gemini-2.0-flash"},
}
TOKENS_PER_MINUTE = {
    "quotaMetric": "generativelanguage.googleapis.com/generate_content_free_tier_input_token_count",
    "quotaId": "GenerateContentInputTokensPerModelPerMinute-FreeTier",
    "quotaDimensions": {"location": "global", "model": "gemini-2.0-flash"},
}


def read_headers(text: str) -> dict[str, str]:
    return dict(line.strip().split(": ") for line in text.strip().splitlines())


def stream(events: list[dict[str, Any]], headers: str = "") -> Response:
    """An answer that arrives in pieces. Claude's have a type, which is also their name."""
    lines = [
        (f"event: {event['type']}\n" if "type" in event else "") + f"data: {json.dumps(event)}\n\n"
        for event in events
    ]
    return Response("".join(lines), headers=read_headers(headers), media_type="text/event-stream")


def answer(usage: Any = None, headers: str = "") -> Response:
    """The answer "Hello", as all companies but Anthropic send it."""
    chunks = [
        {"choices": [{"index": 0, "delta": {"content": "Hello"}, "finish_reason": None}]},
        {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
        {"choices": [], "usage": usage},
    ]
    return stream(chunks, headers)


def claude_answer(
    first_usage: Any, last_usage: Any, declined: tuple[Any, ...] = (), headers: str = ""
) -> Response:
    """The answer "Hello", as Claude sends it. Some models can have declined the question first."""
    handovers = [
        {"type": "fallback", "trigger": topic and {"type": "refusal", "category": topic}}
        for topic in declined
    ]
    hello = {"type": "text_delta", "text": "Hello"}
    events = [
        {"type": "message_start", "message": {"content": [], "usage": first_usage}},
        *({"type": "content_block_start", "index": 0, "content_block": h} for h in handovers),
        {"type": "content_block_delta", "index": 0, "delta": hello},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": last_usage},
        {"type": "message_stop"},
    ]
    return stream(events, headers)


def refusal(content: Any, headers: str = "") -> Response:
    """The answer when a limit was reached. The extra header stops the SDKs from trying again."""
    headers = {"x-should-retry": "false"} | read_headers(headers)
    return JSONResponse(content, 429, headers)


def gemini_refusal(*violations: dict[str, Any]) -> Response:
    """The answer of Gemini when nothing is left of these limits."""
    details = [
        {"@type": "type.googleapis.com/google.rpc.Help", "links": []},
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": violations},
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "34s"},
    ]
    error = {"code": 429, "message": "You exceeded your current quota.", "details": details}
    return refusal([{"error": error | {"status": "RESOURCE_EXHAUSTED"}}])


def ask(browser: Browser, provider: str, model: str = "some-model") -> dict[str, Any]:
    """Ask for a complete answer. Returns the event that tells what it used."""
    events = read_events(browser.ask(uuid4(), "Hi", provider=provider, model=model))
    assert [event["type"] for event in events] == ["token", "usage", "done"]
    assert (events[0]["text"], events[2]["reason"]) == ("Hello", "finished")
    return events[1]


def read_account(browser: Browser, provider: str) -> dict[str, Any]:
    return browser.get(f"/api/usage/account?provider={provider}", headers=KEY).json()


@pytest.mark.parametrize(
    ("provider", "model", "usage", "read", "written", "cost"),
    [
        pytest.param(
            "openai",
            "gpt-6-luna",
            {
                "prompt_tokens": 10_000,
                "completion_tokens": 200,
                "total_tokens": 10_200,
                "prompt_tokens_details": {"cached_tokens": 6_000, "cache_write_tokens": 3_000},
            },
            10_000,
            200,
            # 1,000 x $0.10 + 6,000 x $0.01 + 3,000 x $0.125 + 200 x $0.50 = 635
            0.000635,
            id="openai",
        ),
        pytest.param(
            "gemini",
            "gemini-helium",
            # The total has 120 more tokens, for thinking.
            {"prompt_tokens": 1_000, "completion_tokens": 80, "total_tokens": 1_200},
            1_000,
            200,
            # 1,000 x $1.50 + 200 x $7.50 = 3,000
            0.003,
            id="gemini",
        ),
        pytest.param(
            "mistral",
            "mistral-small-latest",
            {"prompt_tokens": 1_000, "completion_tokens": 100, "total_tokens": 1_100},
            1_000,
            100,
            # 1,000 x $0.15 + 100 x $0.60 = 210
            0.00021,
            id="mistral",
        ),
        pytest.param(
            "grok",
            "grok-4.7",
            {
                "prompt_tokens": 32,
                "completion_tokens": 9,
                "total_tokens": 135,
                "completion_tokens_details": {"reasoning_tokens": 94},
                "cost_in_usd_ticks": 1_585_000,
            },
            32,
            103,
            # 1,585,000 / 10,000,000,000
            0.0001585,
            id="grok",
        ),
        pytest.param(
            "openrouter",
            "openrouter/free",
            {"prompt_tokens": 50, "completion_tokens": 9, "cost": 0, "is_byok": False},
            50,
            9,
            0,
            id="openrouter, free",
        ),
        pytest.param(
            "openrouter",
            "openai/gpt-6-luna",
            {
                "prompt_tokens": 50,
                "completion_tokens": 9,
                "cost": 0.0001,
                "is_byok": True,
                "cost_details": {"upstream_inference_cost": 0.002},
            },
            50,
            9,
            # Both OpenRouter and the company behind it send a bill.
            0.0021,
            id="openrouter, with a key of the user for the company behind it",
        ),
    ],
)
def test_tokens_and_costs(sign_in, company, provider, model, usage, read, written, cost):
    company.reply = answer(usage)

    assert ask(sign_in(), provider, model) == {
        "type": "usage",
        "input": read,
        "output": written,
        "cost_usd": cost,
        "estimated": False,
    }


@pytest.mark.parametrize(
    ("provider", "headers", "expected"),
    [
        pytest.param(
            "openai",
            """
            x-ratelimit-limit-requests: 500
            x-ratelimit-limit-tokens: 200000
            x-ratelimit-limit-project-tokens: 100000
            x-ratelimit-remaining-requests: 499
            x-ratelimit-remaining-tokens: 199984
            x-ratelimit-remaining-project-tokens: 99984
            x-ratelimit-reset-requests: 120ms
            x-ratelimit-reset-tokens: 6m0s
            x-ratelimit-reset-project-tokens: 1s
            """,
            [
                ("requests", None, 500, 499, 0),
                ("tokens", "minute", 200_000, 199_984, 360),
                ("project_tokens", "minute", 100_000, 99_984, 1),
            ],
            id="openai",
        ),
        pytest.param(
            "groq",
            """
            x-ratelimit-limit-requests: 14400
            x-ratelimit-limit-tokens: 18000
            x-ratelimit-remaining-requests: 14370
            x-ratelimit-remaining-tokens: 17997
            x-ratelimit-reset-requests: 2m59.56s
            x-ratelimit-reset-tokens: 7.66s
            """,
            [("requests", "day", 14_400, 14_370, 180), ("tokens", "minute", 18_000, 17_997, 8)],
            id="groq",
        ),
        pytest.param(
            "mistral",
            """
            x-ratelimit-limit-req-minute: 60
            x-ratelimit-remaining-req-minute: 59
            x-ratelimit-limit-tokens-month: 1000000000
            x-ratelimit-remaining-tokens-month: 999998740
            """,
            [
                ("requests", "minute", 60, 59, None),
                ("tokens", "month", 1_000_000_000, 999_998_740, None),
            ],
            id="mistral",
        ),
        pytest.param(
            "grok",
            # Its docs say nothing about these. Other people have seen them.
            """
            x-ratelimit-limit-requests: 9000
            x-ratelimit-limit-tokens: 50000000
            x-ratelimit-remaining-requests: 8999
            x-ratelimit-remaining-tokens: 49999984
            """,
            [
                ("requests", None, 9_000, 8_999, None),
                ("tokens", "minute", 50_000_000, 49_999_984, None),
            ],
            id="grok",
        ),
    ],
)
def test_limits_in_the_headers(sign_in, company, provider, headers, expected):
    browser = sign_in()
    company.reply = answer(headers=headers)

    ask(browser, provider)

    assert read_limits(browser) == expected


def test_the_limits_of_claude(sign_in, company):
    browser = sign_in()
    company.reply = claude_answer(
        {"input_tokens": 10, "output_tokens": 1},
        {"output_tokens": 5},
        headers="""
            anthropic-ratelimit-requests-limit: 4000
            anthropic-ratelimit-requests-remaining: 3999
            anthropic-ratelimit-requests-reset: 2099-01-01T00:00:00Z
            anthropic-ratelimit-input-tokens-limit: 2000000
            anthropic-ratelimit-input-tokens-remaining: 1999000
            anthropic-ratelimit-input-tokens-reset: 2099-01-01T00:00:01Z
            anthropic-ratelimit-tokens-limit: 2400000
            anthropic-ratelimit-tokens-remaining: 2399000
            anthropic-ratelimit-tokens-reset: 2099-01-01T00:00:01Z
        """,
    )

    ask(browser, "anthropic", "claude-opus-5-6")

    [model] = browser.limits()
    assert model.pop("seen_at").endswith("Z")
    assert model == {
        "provider": "anthropic",
        "model": "claude-opus-5-6",
        "name": "Demo One",
        # Not the header with all tokens, because it only repeats the tightest other one.
        "limits": [
            {
                "unit": "requests",
                "per": "minute",
                "limit": 4000,
                "remaining": 3999,
                "resets_at": "2099-01-01T00:00:00Z",
            },
            {
                "unit": "input_tokens",
                "per": "minute",
                "limit": 2_000_000,
                "remaining": 1_999_000,
                "resets_at": "2099-01-01T00:00:01Z",
            },
        ],
    }


@pytest.mark.parametrize("provider", ["gemini", "deepseek", "openrouter"])
def test_some_companies_do_not_tell_their_limits(sign_in, company, provider):
    browser = sign_in()
    company.reply = answer()

    ask(browser, provider)

    assert browser.limits() == []


def test_headers_of_gemini_are_not_read(sign_in, company):
    """It has none today. Its limits are counted here, and that only works for some of them."""
    browser = sign_in()
    headers = "x-ratelimit-limit-tokens: 1000\nx-ratelimit-remaining-tokens: 900"
    for company.reply in (answer(headers=headers), refusal({"error": {}}, headers)):
        browser.ask(uuid4(), "Hi", provider="gemini")
        assert browser.limits() == []


@pytest.mark.parametrize(
    ("reset", "expected"),
    [
        ("2099-01-01T05:30:00+05:30", "2099-01-01T00:00:00Z"),
        ("2026-12-31T00:00:00+23:59:59.999999", "2026-12-30T00:00:00.000001Z"),
        # In UTC, this would be in the year 0.
        ("0001-01-01T00:00:00+05:30", None),
        ("2099-01-01T00:00:00", None),
    ],
)
def test_a_strange_time_from_claude(sign_in, company, reset, expected):
    browser = sign_in()
    company.reply = claude_answer(
        {"input_tokens": 10, "output_tokens": 1},
        {"output_tokens": 5},
        headers=f"""
            anthropic-ratelimit-requests-limit: 4000
            anthropic-ratelimit-requests-remaining: 3999
            anthropic-ratelimit-requests-reset: {reset}
        """,
    )

    ask(browser, "anthropic")

    [model] = browser.limits()
    assert model["limits"][0]["resets_at"] == expected


def test_groq_tells_the_daily_limit_only_when_it_is_reached(sign_in, company):
    browser = sign_in()
    message = (
        "Rate limit reached for model `openai/gpt-oss-20b` in organization `org_1` service tier "
        "`on_demand` on tokens per day (TPD): Limit 200000, Used 199850, Requested 1234. Please "
        "try again in 7m48.768s."
    )
    company.reply = refusal(
        {"error": {"message": message, "type": "tokens", "code": "rate_limit_exceeded"}},
        """
        x-ratelimit-limit-tokens: 8000
        x-ratelimit-remaining-tokens: 7990
        x-ratelimit-reset-tokens: 75ms
        """,
    )

    response = browser.ask(uuid4(), "Hi", provider="groq")

    assert (response.status_code, response.json()["detail"]["code"]) == (429, "rate_limited")
    assert read_limits(browser) == [
        ("tokens", "minute", 8_000, 7_990, 0),
        ("tokens", "day", 200_000, 150, 86_400),
    ]


@pytest.mark.parametrize("provider", ["groq", "anthropic"])
def test_nobody_has_to_wait_long_for_a_second_try(sign_in, company, provider):
    company.reply = JSONResponse({"error": {"message": "Slow down"}}, 429, {"retry-after": "12"})
    asked_before = len(company.requests)

    response = sign_in().ask(uuid4(), "Hi", provider=provider)

    assert (response.status_code, response.json()["detail"]["code"]) == (429, "rate_limited")
    assert len(company.requests) == asked_before + 1


def test_a_second_try_after_a_short_wait(sign_in, company):
    replies = [JSONResponse({}, 429, {"retry-after": "0.01"}), answer()]

    async def reply(*request: Any) -> None:
        await replies.pop(0)(*request)

    company.reply = reply

    ask(sign_in(), "groq")

    assert replies == []


def test_gemini_tells_its_limits_only_when_they_are_reached(sign_in, company):
    browser = sign_in()
    company.reply = gemini_refusal(
        REQUESTS_PER_DAY | {"quotaValue": "20"}, TOKENS_PER_MINUTE | {"quotaValue": "250000"}
    )

    response = browser.ask(uuid4(), "Hi", provider="gemini")

    assert (response.status_code, response.json()["detail"]["code"]) == (429, "rate_limited")
    # How they are counted from now on is in test_usage.py.
    [requests, tokens] = read_limits(browser)
    assert requests[:4] == ("requests", "day", 20, 0)
    assert tokens[:4] == ("input_tokens", "minute", 250_000, 0)


@pytest.mark.parametrize(
    "zero",
    [
        # Real errors look like this, because Google leaves out a number that is zero.
        pytest.param({}, id="left out"),
        pytest.param({"quotaValue": "0"}, id="written"),
    ],
)
def test_a_model_that_the_free_tier_of_gemini_does_not_have(sign_in, company, zero):
    """Its limits are zero, so waiting would not help. Another model does."""
    browser, chat_id = sign_in(), uuid4()
    company.reply = gemini_refusal(TOKENS_PER_MINUTE | zero, REQUESTS_PER_DAY | zero)

    response = browser.ask(chat_id, "Hi", provider="gemini")

    assert (response.status_code, response.json()["detail"]["code"]) == (404, "model_not_found")
    assert browser.turns(chat_id)[0]["problem"] == "model_not_found"
    assert browser.limits() == []


@pytest.mark.parametrize(
    ("violations", "limits"),
    [
        pytest.param(
            [TOKENS_PER_MINUTE, REQUESTS_PER_DAY | {"quotaValue": "20"}],
            [("requests", "day", 20, 0)],
            id="only one limit is zero",
        ),
        pytest.param([{"description": "Too much money in 10 minutes."}], [], id="another limit"),
        pytest.param([REQUESTS_PER_DAY | {"quotaValue": "many"}], [], id="nonsense"),
        pytest.param([], [], id="no limit at all"),
    ],
)
def test_when_waiting_can_help_with_gemini(sign_in, company, violations, limits):
    browser = sign_in()
    company.reply = gemini_refusal(*violations)

    response = browser.ask(uuid4(), "Hi", provider="gemini")

    assert (response.status_code, response.json()["detail"]["code"]) == (429, "rate_limited")
    if limits:
        assert [limit[:4] for limit in read_limits(browser)] == limits
    else:
        assert browser.limits() == []


def test_a_very_long_name_of_a_limit(sign_in, company):
    """Looking for the limit in all of it would take longer than a second."""
    browser = sign_in()
    company.reply = gemini_refusal({"quotaId": "Requests" * 4_000, "quotaValue": "1"})

    response = browser.ask(uuid4(), "Hi", provider="gemini")

    assert response.json()["detail"]["code"] == "rate_limited"
    assert response.elapsed.total_seconds() < 1
    assert browser.limits() == []


def test_claude_counts_the_cache_separately(sign_in, company):
    company.reply = claude_answer(
        {
            "input_tokens": 1_000,
            "cache_read_input_tokens": 40_000,
            "cache_creation_input_tokens": 2_000,
            "output_tokens": 1,
        },
        {"input_tokens": None, "output_tokens": 500},
    )

    # The same sum as in the first test of test_prices.py.
    usage = ask(sign_in(), "anthropic", "claude-opus-5-6")

    assert (usage["input"], usage["output"], usage["cost_usd"]) == (43_000, 500, 0.032)


@pytest.mark.parametrize(
    ("topic", "written", "read_together", "written_together", "cost"),
    [
        # The second model costs 1,000 x $5 + 100 x $25 = 7,500 for a million.
        pytest.param("cyber", 0, 1_000, 100, 0.0075, id="declined for free"),
        pytest.param("something new", 0, 1_000, 100, 0.0075, id="declined for an unknown reason"),
        # The first one also costs 1,000 x $4 = 4,000.
        pytest.param("bio", 0, 2_000, 100, 0.0115, id="declined, but billed"),
        # Here it wrote something, for 10 x $20 = 200 more.
        pytest.param("cyber", 10, 2_000, 110, 0.0117, id="declined in the middle"),
    ],
)
def test_a_question_that_claude_hands_over(
    sign_in, company, topic, written, read_together, written_together, cost
):
    browser = sign_in()
    first = {"type": "message", "model": "claude-opus-5-6", "input_tokens": 1_000}
    second = {"type": "fallback_message", "model": "claude-opus-4-8", "input_tokens": 1_000}
    company.reply = claude_answer(
        {"input_tokens": 1_000, "output_tokens": 1},
        {
            "input_tokens": 1_000,
            "output_tokens": 100,
            "iterations": [first | {"output_tokens": written}, second | {"output_tokens": 100}],
        },
        declined=(topic,),
    )

    usage = ask(browser, "anthropic", "claude-opus-5-6")

    assert (usage["input"], usage["output"], usage["cost_usd"]) == (
        read_together,
        written_together,
        cost,
    )
    # It counts for the model that answered.
    [model] = browser.usage()["models"]
    assert (model["model"], model["name"]) == ("claude-opus-4-8", "claude-opus-4-8")


@pytest.mark.parametrize(
    "name",
    [KEY_TEXT, f"claude-{KEY_TEXT}", "a model", "x" * 201, ["x"], None],
)
def test_a_strange_name_of_a_model_is_not_saved(sign_in, company, name):
    browser, chat_id = sign_in(), uuid4()
    work = {"type": "fallback_message", "model": name, "input_tokens": 1_000, "output_tokens": 100}
    company.reply = claude_answer({}, {"iterations": [work]})

    response = browser.ask(chat_id, "Hi", provider="anthropic", model="claude-opus-5-6")

    assert read_events(response)[-1]["answered_by"] is None
    assert browser.turns(chat_id)[0]["answered_by"] is None
    [model] = browser.usage()["models"]
    assert (model["model"], model["name"]) == ("claude-opus-5-6", "Demo One")


@pytest.mark.parametrize("provider", ["groq", "gemini", "anthropic"])
def test_an_error_does_not_repeat_the_photo(sign_in, company, provider):
    photo = base64.b64encode(JPEG * 20).decode()
    message = f"Invalid value: 'data:image/jpeg;base64,{photo}'. Send another one."
    company.reply = JSONResponse({"error": {"message": message}}, status_code=400)
    browser = sign_in()

    response = browser.ask(
        uuid4(), "Look", provider=provider, attachment_ids=[browser.add("photo")]
    )

    assert response.json()["detail"] == {
        "code": "bad_request",
        "message": "Invalid value: 'the photo'. Send another one.",
    }


def test_a_refusal_of_claude_does_not_repeat_the_key(sign_in, company):
    details = {"type": "refusal", "category": "cyber", "explanation": f"Not with {KEY_TEXT}."}
    company.reply = stream(
        [
            {"type": "message_start", "message": {"content": [], "usage": {}}},
            {
                "type": "message_delta",
                "delta": {"stop_reason": "refusal", "stop_details": details},
                "usage": {},
            },
            {"type": "message_stop"},
        ]
    )

    response = sign_in().ask(uuid4(), "Hi", provider="anthropic")

    last_event = read_events(response)[-1]
    assert (last_event["reason"], last_event["message"]) == ("refused", "Not with your key.")


@pytest.mark.parametrize(
    "usage",
    [
        None,
        [],
        "free",
        {},
        {"prompt_tokens": "many", "completion_tokens": 5},
        {"prompt_tokens": 10, "completion_tokens": -5},
        {"prompt_tokens": 10**30, "completion_tokens": 5},
        {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    ],
)
def test_without_useful_numbers_the_tokens_are_estimated(sign_in, company, usage):
    company.reply = answer(usage)

    # "Hi" and "Hello" have 2 and 5 letters. A token is about 4 of them.
    assert ask(sign_in(), "groq", "openai/gpt-oss-20b") == {
        "type": "usage",
        "input": 1,
        "output": 2,
        # 1 x $0.17 + 2 x $0.36 = 0.89
        "cost_usd": 0.00000089,
        "estimated": True,
    }


@pytest.mark.parametrize(
    "usage",
    [
        None,
        "free",
        {"input_tokens": None, "output_tokens": 5},
        {"iterations": [{"type": "message", "input_tokens": "many", "output_tokens": 5}]},
        # Far too many for any answer, and also for the database.
        {"iterations": [{"type": "message", "input_tokens": 9e7, "output_tokens": 9e7}] * 20},
    ],
)
def test_without_useful_numbers_from_claude_they_are_estimated(sign_in, company, usage):
    company.reply = claude_answer(None, usage, declined=(None,))

    result = ask(sign_in(), "anthropic", "claude-opus-5-6")

    # 1 x $4 + 2 x $20 = 44
    assert (result["cost_usd"], result["estimated"]) == (0.000044, True)


def test_what_makes_no_sense_is_left_out(sign_in, company):
    browser = sign_in()
    company.reply = answer(
        {
            "prompt_tokens": 1_000,
            "completion_tokens": 100,
            "total_tokens": "?",
            "prompt_tokens_details": {"cached_tokens": 5_000_000, "cache_write_tokens": [1]},
            "cost": "NaN",
            "cost_in_usd_ticks": {"usd": 1},
        },
        """
        x-ratelimit-limit-requests: many
        x-ratelimit-remaining-requests: 5
        x-ratelimit-limit-tokens: 8000
        x-ratelimit-remaining-tokens: 1e999
        x-ratelimit-limit-project-tokens: 5000
        x-ratelimit-remaining-project-tokens: 9000
        x-ratelimit-reset-project-tokens: soon
        """,
    )

    usage = ask(browser, "groq", "openai/gpt-oss-20b")

    # No more than all of the 1,000 tokens can come from the cache: 1,000 x $0.09 + 100 x $0.36.
    assert (usage["cost_usd"], usage["estimated"]) == (0.000126, False)
    assert read_limits(browser) == [("project_tokens", "minute", 5_000, 5_000, None)]


def test_the_account_at_deepseek(sign_in, company):
    company.reply = JSONResponse(
        {
            "is_available": True,
            "balance_infos": [
                {"currency": "CNY", "total_balance": "110.00", "granted_balance": "10.00"},
                {"currency": "USD", "total_balance": "4.82", "granted_balance": "0.00"},
            ],
        }
    )

    assert read_account(sign_in(), "deepseek") == {
        "balances": [{"currency": "CNY", "amount": 110}, {"currency": "USD", "amount": 4.82}],
        "spent": None,
        "limits": [],
    }
    assert company.requests[-1].url.path == "/user/balance"
    assert company.requests[-1].headers["Authorization"] == "Bearer test-key-0123456789"


def test_the_account_at_openrouter(sign_in, company):
    budget = {
        "limit_usd": 5,
        "spend_usd": 1.37,
        "remaining_usd": 3.63,
        "reset_interval": "monthly",
        "resets_at": "2027-02-01T00:00:00.000Z",
    }
    company.reply = JSONResponse(
        {
            "data": {
                "budgets": [budget],
                "effective_budget": budget,
                "usage": 12.482,
                "usage_daily": 0.0213,
                "usage_weekly": 0.42,
                "usage_monthly": 1.37,
                "free_model_daily_requests": {"used": 10, "limit": 1000, "remaining": 990},
            }
        }
    )

    tomorrow = datetime.now(UTC).date() + timedelta(days=1)
    assert read_account(sign_in(), "openrouter") == {
        "balances": [],
        "spent": {"day": 0.0213, "week": 0.42, "month": 1.37, "total": 12.482},
        "limits": [
            {
                "unit": "usd",
                "per": "month",
                "limit": 5,
                "remaining": 3.63,
                "resets_at": "2027-02-01T00:00:00Z",
            },
            {
                "unit": "free_requests",
                "per": "day",
                "limit": 1000,
                "remaining": 990,
                "resets_at": f"{tomorrow}T00:00:00Z",
            },
        ],
    }
    assert company.requests[-1].url.path == "/key"


@pytest.mark.parametrize("provider", ["deepseek", "openrouter"])
@pytest.mark.parametrize("content", [{}, {"data": 5}, {"balance_infos": [3, {}]}])
def test_an_account_that_makes_no_sense(sign_in, company, provider, content):
    company.reply = JSONResponse(content)

    assert read_account(sign_in(), provider) == {"balances": [], "spent": None, "limits": []}


def test_others_do_not_wait_for_a_slow_company(sign_in, company, monkeypatch):
    """More requests wait for it than there are connections to the database."""
    asha, ben = sign_in(), sign_in()
    asha.chats()
    ben.chats()

    async def slow_reply(scope: Any, receive: Any, send: Any) -> None:
        await asyncio.sleep(4)

    company.reply = slow_reply
    company.requests.clear()
    monkeypatch.setattr("app.usage.account.LONGEST_WAIT", 3)
    path = "/api/usage/account?provider=deepseek"
    with ThreadPoolExecutor(max_workers=20) as pool:
        waiting = [pool.submit(asha.get, path, headers=KEY) for _ in range(20)]
        give_up_at = time.monotonic() + 2
        while len(company.requests) < 20 and time.monotonic() < give_up_at:
            time.sleep(0.05)

        assert ben.get("/api/conversations", timeout=0.9).status_code == 200
        assert not any(request.done() for request in waiting)

    for request in waiting:
        reply = request.result()
        assert (reply.status_code, reply.json()["detail"]["code"]) == (502, "provider_error")


def test_an_account_needs_a_valid_key_and_a_provider_that_has_one(sign_in, company):
    browser = sign_in()
    company.reply = JSONResponse({"error": {"message": "Invalid API Key"}}, 401)

    response = browser.get(
        "/api/usage/account?provider=openrouter", headers={"X-Provider-Key": "wrong-key"}
    )
    assert (response.status_code, response.json()["detail"]["code"]) == (401, "invalid_key")

    response = browser.get("/api/usage/account?provider=groq", headers={"X-Provider-Key": "key"})
    assert response.status_code == 422


@pytest.mark.parametrize(
    "path",
    [
        "/api/usage/account?provider=deepseek",
        "/api/models?provider=anthropic",
        "/api/models?provider=groq",
        # Here, the first request only checks the key.
        "/api/models?provider=openrouter",
    ],
)
@pytest.mark.parametrize(
    "reply",
    [
        pytest.param(Response('{"data": ', media_type="application/json"), id="half of it"),
        pytest.param(Response("<h1>Back soon</h1>", media_type="text/html"), id="a web page"),
        pytest.param(JSONResponse([]), id="a list"),
    ],
)
def test_a_reply_that_is_not_a_json_object(sign_in, company, path, reply):
    company.reply = reply

    response = sign_in().get(path, headers=KEY)

    assert response.status_code == 502
    assert response.json() == {"detail": {"code": "provider_error", "message": ""}}


def test_half_an_emoji_in_an_error(sign_in, company):
    text = '{"error": {"message": "Sorry \\ud83d"}}'
    company.reply = Response(text, status_code=400, media_type="application/json")

    response = sign_in().get("/api/models?provider=groq", headers=KEY)

    assert response.json()["detail"]["message"] == "Sorry \N{REPLACEMENT CHARACTER}"


def test_a_key_that_cannot_be_sent(sign_in, company):
    """Headers only hold plain letters, and so do the keys of all companies."""
    browser, chat_id, asked_before = sign_in(), uuid4(), len(company.requests)
    key = "schl\N{LATIN SMALL LETTER U WITH DIAERESIS}ssel".encode("latin-1")

    responses = [
        browser.get("/api/models?provider=anthropic", headers={"X-Provider-Key": key}),
        browser.get("/api/models?provider=gemini", headers={"X-Provider-Key": key}),
        browser.get("/api/usage/account?provider=deepseek", headers={"X-Provider-Key": key}),
        browser.ask(chat_id, "Hi", provider="anthropic", key=key),
        browser.ask(chat_id, "Hi", provider="gemini", key=key),
    ]

    for response in responses:
        assert response.status_code == 401
        assert response.json() == {"detail": {"code": "invalid_key", "message": ""}}
    assert [turn["problem"] for turn in browser.turns(chat_id)] == ["invalid_key"] * 2
    assert len(company.requests) == asked_before


# Photos


@pytest.mark.parametrize(
    "provider",
    ["anthropic", "openai", "gemini", "groq", "mistral", "deepseek", "grok", "openrouter"],
)
def test_photos_in_the_format_of_each_company(sign_in, company, provider):
    browser, chat_id, bodies = sign_in(), uuid4(), []
    hello = {"input_tokens": 9, "output_tokens": 1}
    reply = claude_answer(hello, hello) if provider == "anthropic" else answer()

    async def listen(scope: Any, receive: Any, send: Any) -> None:
        bodies.append(await Request(scope, receive).json())
        await reply(scope, receive, send)

    company.reply = listen
    photos = [browser.add("photo"), browser.add("photo")]

    browser.ask(chat_id, "", provider=provider, attachment_ids=photos)
    browser.ask(chat_id, "And now?", provider=provider, attachment_ids=[browser.add("photo")])
    browser.ask(chat_id, "Thanks", provider=provider)

    data = base64.b64encode(JPEG).decode()
    if provider == "anthropic":
        source = {"type": "base64", "media_type": "image/jpeg", "data": data}
        photo = {"type": "image", "source": source}
    else:
        photo = {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{data}"}}
    text = {"type": "text", "text": "And now?"}
    assert bodies[-1]["messages"] == [
        # There is no empty text here, because Claude would refuse it.
        {"role": "user", "content": [photo, photo]},
        {"role": "assistant", "content": "Hello"},
        {"role": "user", "content": [photo, text] if provider == "anthropic" else [text, photo]},
        {"role": "assistant", "content": "Hello"},
        # Without photos, everything is as simple as before.
        {"role": "user", "content": "Thanks"},
    ]


@pytest.mark.parametrize("provider", ["anthropic", "openai"])
def test_requests_are_the_same_as_those_of_the_sdk(company, pretend_server, provider):
    """The adapters write the body themselves, and keep no photo while the answer is written."""
    requests, address = [], pretend_server[1]

    async def listen(scope: Any, receive: Any, send: Any) -> None:
        request = Request(scope, receive)
        requests.append(
            (request.url.path, request.url.query, request.headers, await request.body())
        )
        await (claude_answer({}, {}) if provider == "anthropic" else answer())(scope, receive, send)

    company.reply = listen
    messages = [
        {"role": "system", "content": "Be brief."},
        {"role": "user", "content": 'Nam\u00e1ste "\U0001f600"\n\u2028', "photos": [JPEG, JPEG]},
        {"role": "assistant", "content": "Hello"},
        {"role": "user", "content": "And now?"},
    ]

    async def ask_with_the_sdk() -> None:
        if provider == "anthropic":
            async with anthropic.AsyncAnthropic(api_key=KEY_TEXT, base_url=address) as client:
                await client.beta.messages.create(
                    model="demo-1",
                    max_tokens=64_000,
                    system="Be brief.",
                    messages=list(map(_to_claude, messages[1:])),
                    stream=True,
                    fallbacks="default",
                    betas=["server-side-fallback-2026-07-01"],
                )
        else:
            async with openai.AsyncOpenAI(api_key=KEY_TEXT, base_url=address) as client:
                await client.chat.completions.create(
                    model="demo-1",
                    messages=list(map(_to_openai, messages)),
                    stream=True,
                    stream_options={"include_usage": True},
                )

    async def ask_with_the_adapter() -> None:
        adapter = await chat.get_adapter(provider)
        async for _ in await adapter.stream("demo-1", messages, KEY_TEXT):
            assert messages[1]["photos"] == [b"", b""]

    asyncio.run(ask_with_the_sdk())
    asyncio.run(ask_with_the_adapter())

    expected, sent = requests
    assert sent == expected


def test_groq_takes_three_photos(sign_in, company):
    browser, bodies = sign_in(), []

    async def listen(scope: Any, receive: Any, send: Any) -> None:
        bodies.append(await Request(scope, receive).json())
        await answer()(scope, receive, send)

    company.reply = listen
    ids = [browser.add("photo", f"{number}.jpg") for number in range(5)]

    browser.ask(uuid4(), "Look", attachment_ids=ids)

    text, *photos = bodies[0]["messages"][0]["content"]
    assert len(photos) == 3
    assert '"0.jpg"' in text["text"] and '"1.jpg"' in text["text"] and "2.jpg" not in text["text"]


@pytest.mark.parametrize(
    ("provider", "entry", "expected"),
    [
        ("anthropic", {"capabilities": {"image_input": {"supported": True}}}, True),
        ("anthropic", {"capabilities": {"image_input": {"supported": False}}}, False),
        ("anthropic", {"capabilities": None}, None),
        ("grok", {"input_modalities": ["text", "image"]}, True),
        ("openrouter", {"architecture": {"input_modalities": ["text"]}}, False),
        ("openrouter", {"architecture": {"input_modalities": ["image", "text"]}}, True),
        ("openrouter", {"architecture": "strange"}, None),
        ("mistral", {"capabilities": {"completion_chat": True, "vision": True}}, True),
        ("mistral", {"capabilities": {"vision": "maybe"}}, None),
        ("groq", {}, None),
        # These are in the list that the prices come from.
        ("groq", {"id": "blind-1"}, False),
        ("openai", {"id": "gpt-6-luna-2026-01-31"}, True),
        # But what the company says itself counts more.
        ("groq", {"id": "blind-1", "input_modalities": ["text", "image"]}, True),
    ],
)
def test_which_models_can_see(sign_in, company, provider, entry, expected):
    entry = {"id": "some-model", "display_name": "Some Model", "type": "model"} | entry
    browser = sign_in()
    company.reply = JSONResponse({"data": [entry], "models": [entry], "has_more": False})

    [model] = browser.get(f"/api/models?provider={provider}", headers=KEY).json()

    assert model["sees_photos"] is expected
    if expected is False:
        # The server remembers it, and does not even ask.
        asked_before = len(company.requests)
        photo = browser.add("photo")
        response = browser.ask(
            uuid4(), "Look", provider=provider, model=entry["id"], attachment_ids=[photo]
        )
        assert response.json()["detail"]["code"] == "no_photos"
        assert len(company.requests) == asked_before
