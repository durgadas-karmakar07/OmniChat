"""What answers used and cost is added up, and only the user can see it."""

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import NullPool, Update, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Conversation, Limits, Usage
from app.db.session import create_engine
from app.llm.base import Attempt, ProviderError
from app.usage.limits import Limit
from tests.helpers import (
    Browser,
    PretendProvider,
    answer,
    read_events,
    read_limits,
    token,
)

GROQ = {"provider": "groq", "model": "openai/gpt-oss-20b", "model_name": "gpt-oss-20b"}
CLAUDE = {"provider": "anthropic", "model": "claude-opus-5-6", "model_name": "Claude Opus 5.6"}
GEMINI = {"provider": "gemini", "model": "gemini-4-helium", "model_name": "Gemini 4 Helium"}

# 1,000 x $0.17 + 500 x $0.36 = 350, for a million tokens
CHEAP = Attempt("openai/gpt-oss-20b", input_tokens=1_000, output_tokens=500)
# 1,000 new x $4 + 1,000 from the cache x $0.20 + 100 x $20 = 6,200, for a million tokens
DEAR = Attempt("claude-opus-5-6", input_tokens=2_000, cached_tokens=1_000, output_tokens=100)


def change_database(change: Update) -> None:
    """Change something that the API itself never changes."""

    async def execute() -> None:
        engine = create_engine(poolclass=NullPool)
        async with engine.begin() as connection:
            await connection.execute(change)
        await engine.dispose()

    asyncio.run(execute())


def set_time(chat_id: UUID, moment: Any) -> None:
    """Pretend that the answers of a chat were written at another time."""
    answers = update(Usage).where(Usage.conversation_id == chat_id)
    change_database(answers.values(created_at=moment))


def let_time_pass(chat_id: UUID, time: timedelta) -> None:
    """Pretend that the owner of a chat did everything so much earlier."""
    owner = select(Conversation.user_id).where(Conversation.id == chat_id).scalar_subquery()
    answers = update(Usage).where(Usage.user_id == owner)
    change_database(answers.values(created_at=Usage.created_at - time))
    limits = update(Limits).where(Limits.user_id == owner)
    change_database(limits.values(seen_at=Limits.seen_at - time))


def test_the_summary(sign_in, provider):
    browser, first, second = sign_in(), uuid4(), uuid4()
    provider.reply = answer("Yes.", attempts=[CHEAP])
    browser.ask(first, "First chat", **GROQ)
    provider.reply = answer("Yes.", attempts=[DEAR])
    browser.ask(second, "Second chat", **CLAUDE)
    set_time(first, datetime(2026, 12, 30, 12, tzinfo=UTC))
    set_time(second, datetime(2026, 12, 31, 12, tzinfo=UTC))
    # Nobody knows the price of this model, and it doesn't count its tokens.
    provider.reply = [token("Hello!"), answer()[-1]]
    browser.ask(second, "Third question", provider="groq")

    today = datetime.now(UTC).date().isoformat()
    cheap = {
        "answers": 1,
        "input_tokens": 1_000,
        "cached_tokens": 0,
        "output_tokens": 500,
        "cost_usd": 0.00035,
        "estimated_answers": 0,
        "unpriced_answers": 0,
    }
    dear = {
        "answers": 1,
        "input_tokens": 2_000,
        "cached_tokens": 1_000,
        "output_tokens": 100,
        "cost_usd": 0.0062,
        "estimated_answers": 0,
        "unpriced_answers": 0,
    }
    # The model read "Second chat", "Yes." and "Third question". Those are 29 letters.
    unknown = {
        "answers": 1,
        "input_tokens": 8,
        "cached_tokens": 0,
        "output_tokens": 2,
        "cost_usd": 0,
        "estimated_answers": 1,
        "unpriced_answers": 1,
    }
    summary = browser.usage()
    assert datetime.fromisoformat(summary.pop("prices_date"))
    assert summary == {
        "total": {
            "answers": 3,
            "input_tokens": 3_008,
            "cached_tokens": 1_000,
            "output_tokens": 602,
            "cost_usd": 0.00655,
            "estimated_answers": 1,
            "unpriced_answers": 1,
        },
        "days": [
            {"date": "2026-12-30", "provider": "groq", **cheap},
            {"date": "2026-12-31", "provider": "anthropic", **dear},
            {"date": today, "provider": "groq", **unknown},
        ],
        "models": [
            {
                "provider": "anthropic",
                "model": "claude-opus-5-6",
                "name": "Claude Opus 5.6",
                **dear,
            },
            {
                "provider": "groq",
                "model": "openai/gpt-oss-20b",
                "name": "gpt-oss-20b",
                **cheap,
            },
            {"provider": "groq", "model": "demo-1", "name": "Demo One", **unknown},
        ],
        "chats": [
            {
                "id": str(second),
                "title": "Second chat",
                "answers": 2,
                "input_tokens": 2_008,
                "cached_tokens": 1_000,
                "output_tokens": 102,
                "cost_usd": 0.0062,
                "estimated_answers": 1,
                "unpriced_answers": 1,
            },
            {"id": str(first), "title": "First chat", **cheap},
        ],
    }


def test_a_model_keeps_its_name_after_a_fallback(sign_in, provider):
    """Another model that took over is only known by its id, such as claude-opus-4-8."""
    browser = sign_in()
    provider.reply = answer("Yes.")
    browser.ask(uuid4(), "Hello", model="claude-opus-4-8", model_name="Claude Opus 4.8")
    provider.reply[-1] |= {"answered_by": "claude-opus-4-8"}
    browser.ask(uuid4(), "Hello", model="claude-opus-5-6", model_name="Claude Opus 5.6")

    [model] = browser.usage()["models"]
    assert (model["name"], model["answers"]) == ("Claude Opus 4.8", 2)


def test_a_new_user_has_used_nothing(sign_in):
    browser = sign_in()

    summary = browser.usage()

    assert summary["total"]["answers"] == summary["total"]["cost_usd"] == 0
    assert summary["days"] == summary["models"] == summary["chats"] == browser.limits() == []


def test_trying_again_and_deleting_do_not_make_it_cheaper(sign_in, provider):
    browser, chat_id, question_id = sign_in(), uuid4(), uuid4()
    provider.reply = answer("A first try.", attempts=[CHEAP])
    browser.ask(chat_id, "Write a slogan.", question_id, **GROQ)
    provider.reply = answer("A better one.", attempts=[DEAR])
    browser.ask(chat_id, "Write a slogan.", question_id, **CLAUDE)

    [turn] = browser.turns(chat_id)
    assert (turn["input_tokens"], turn["cost_usd"], turn["estimated"]) == (2_000, 0.0062, False)
    # $0.00035 for the first answer and $0.0062 for the second one.
    [chat] = browser.chats()
    assert (chat["cost_usd"], chat["estimated"]) == (0.00655, False)
    before = browser.usage()
    assert before["total"]["cost_usd"] == 0.00655

    browser.delete(f"/api/conversations/{chat_id}")

    assert browser.usage() == before | {"chats": []}


def test_nobody_sees_what_others_used(sign_in, provider):
    asha, ben, chat_id = sign_in(), sign_in(), uuid4()
    limit = Limit(unit="requests", per="day", limit=100, remaining=99, resets_at=None)
    provider.reply = [{"type": "limits", "limits": [limit]}, *answer("Yes.", attempts=[CHEAP])]
    asha.ask(chat_id, "Is this private?", **GROQ)

    # Not even if he knows the id of the chat.
    assert ben.ask(chat_id, "What did this cost?", **GROQ).status_code == 404

    assert (asha.usage()["total"]["answers"], len(asha.limits())) == (1, 1)
    summary = ben.usage()
    assert summary["total"]["answers"] == 0
    assert summary["days"] == summary["models"] == summary["chats"] == []
    assert ben.limits() == ben.chats() == []


def test_a_stopped_answer_is_estimated(sign_in, provider):
    browser, chat_id = sign_in(), uuid4()
    provider.reply = [token("वर्षा"), 20.0]

    browser.ask(chat_id, "Tell me a story.", leave=True, **GROQ)

    # The server notices it a moment later.
    give_up_at = time.monotonic() + 5
    while (turn := browser.turns(chat_id)[0])["status"] == "writing":
        assert time.monotonic() < give_up_at, "The answer was not saved"
        time.sleep(0.05)
    # The question has 16 bytes. The answer has 5 letters, but 15 bytes, because each letter
    # of Hindi needs 3. A token is about 4 bytes, so this is 4 x $0.17 + 4 x $0.36 = 2.12.
    assert (turn["input_tokens"], turn["output_tokens"]) == (4, 4)
    assert (turn["cost_usd"], turn["estimated"]) == (0.00000212, True)
    assert browser.chats()[0]["estimated"] is True


def test_a_provider_that_fails_at_once_costs_nothing(sign_in, provider):
    browser, chat_id = sign_in(), uuid4()
    limit = Limit(unit="requests", per="day", limit=20, remaining=0, resets_at=None)

    provider.reply = [ProviderError("rate_limited", "Slow down", [limit])]
    browser.ask(chat_id, "Are you there?")
    provider.reply = [0.01, ProviderError("provider_error", "Sorry")]
    browser.ask(chat_id, "And now?")

    assert browser.usage()["total"]["answers"] == 0
    assert [turn["cost_usd"] for turn in browser.turns(chat_id)] == [None, None]
    assert browser.chats()[0] | {"id": "", "title": ""} == {
        "id": "",
        "title": "",
        "cost_usd": None,
        "estimated": False,
    }
    # It did tell why, though.
    assert browser.limits()[0]["limits"][0]["remaining"] == 0


def test_a_provider_that_fails_in_the_middle_is_estimated(sign_in, provider):
    browser, chat_id = sign_in(), uuid4()
    limit = Limit(unit="tokens", per="day", limit=9_000, remaining=0, resets_at=None)
    provider.reply = [token("Once upon a"), ProviderError("rate_limited", "Slow down", [limit])]

    events = read_events(browser.ask(chat_id, "Tell me a story.", **GROQ))

    assert [event["type"] for event in events] == ["token", "error"]
    total = browser.usage()["total"]
    assert (total["input_tokens"], total["output_tokens"]) == (4, 3)
    assert total["estimated_answers"] == 1
    assert browser.limits()[0]["limits"][0]["limit"] == 9_000


def test_an_answer_counts_even_if_its_chat_is_deleted_meanwhile(sign_in, provider):
    browser, chat_id = sign_in(), uuid4()
    provider.reply = [token("Once"), 0.5, *answer(" upon a time", attempts=[CHEAP])]

    with ThreadPoolExecutor() as pool:
        response = pool.submit(browser.ask, chat_id, "Tell me a story.", **GROQ)
        while not browser.chats():
            time.sleep(0.02)
        assert browser.delete(f"/api/conversations/{chat_id}").status_code == 204

        assert read_events(response.result())[-1]["reason"] == "finished"

    assert browser.chats() == []
    summary = browser.usage()
    assert (summary["total"]["cost_usd"], summary["chats"]) == (0.00035, [])


def test_two_answers_at_once(sign_in, provider):
    browser, chat_id = sign_in(), uuid4()
    limit = Limit(unit="requests", per="day", limit=100, remaining=99, resets_at=None)
    limits = {"type": "limits", "limits": [limit]}
    provider.reply = [limits, token("Once"), 0.3, *answer(" upon", attempts=[CHEAP])]

    with ThreadPoolExecutor() as pool:
        asked = [
            pool.submit(browser.ask, chat, "Tell me a story.", **GROQ)
            for chat in (chat_id, chat_id, uuid4())
        ]
        for response in asked:
            assert read_events(response.result())[-1]["reason"] == "finished"

    assert browser.usage()["total"]["cost_usd"] == 0.00105
    assert len(browser.limits()) == 1


def test_a_day_begins_at_midnight_where_the_user_is(sign_in, provider):
    """The clocks in India are 5.5 hours ahead of UTC."""
    browser, evening, night = sign_in(), uuid4(), uuid4()
    provider.reply = answer("Yes.", attempts=[CHEAP])
    browser.ask(evening, "Is it late?", **GROQ)
    browser.ask(night, "Is it late?", **GROQ)
    set_time(evening, datetime(2026, 12, 30, 18, 29, 59, tzinfo=UTC))
    set_time(night, datetime(2026, 12, 30, 20, tzinfo=UTC))

    def count(first_day: str, last_day: str, timezone: str) -> list[tuple[str, int]]:
        days = browser.usage(first_day, last_day, timezone)["days"]
        return [(day["date"], day["answers"]) for day in days]

    india = "Asia/Kolkata"
    assert count("2026-12-30", "2026-12-31", india) == [("2026-12-30", 1), ("2026-12-31", 1)]
    assert count("2026-12-31", "2026-12-31", india) == [("2026-12-31", 1)]
    assert count("2026-12-30", "2026-12-31", "UTC") == [("2026-12-30", 2)]
    assert count("2026-12-31", "2026-12-31", "UTC") == []


@pytest.mark.parametrize(
    ("first_day", "last_day", "timezone"),
    [
        pytest.param("2026-12-01", "2026-12-31", "Mars/Phobos", id="an unknown time zone"),
        pytest.param("2026-12-01", "2026-12-31", "UTC\0", id="nonsense"),
        pytest.param("2026-12-31", "2026-12-30", "UTC", id="the last day comes first"),
        pytest.param("yesterday", "2026-12-30", "UTC", id="not a date"),
    ],
)
def test_a_time_that_makes_no_sense(sign_in, first_day, last_day, timezone):
    days = {"from": first_day, "to": last_day, "timezone": timezone}

    assert sign_in().get("/api/usage/summary", params=days).status_code == 422


def test_older_limits_do_not_replace_newer_ones(sign_in, provider):
    """An answer that takes long can end after one that was started later."""
    browser = sign_in()

    def limits(remaining: int) -> dict[str, object]:
        limit = Limit(unit="requests", per="day", limit=100, remaining=remaining, resets_at=None)
        return {"type": "limits", "limits": [limit]}

    with ThreadPoolExecutor() as pool:
        provider.reply = [limits(99), token("Once"), 0.6, *answer(" upon a time")]
        slow = pool.submit(browser.ask, uuid4(), "Tell me a story.")
        time.sleep(0.3)
        provider.reply = [limits(98), *answer("Yes.")]
        browser.ask(uuid4(), "Are you there?")
        slow.result()

    [model] = browser.limits()
    assert model["limits"][0]["remaining"] == 98
    assert datetime.now(UTC) - datetime.fromisoformat(model["seen_at"]) < timedelta(seconds=10)


def test_an_answer_is_safe_when_its_limits_cannot_be_saved(sign_in, provider, monkeypatch, caplog):
    async def fail(session: AsyncSession, *_: Any) -> None:
        await session.execute(text("SELECT 'secret'::integer"))

    monkeypatch.setattr("app.db.conversations.save_limits", fail)
    browser, chat_id = sign_in(), uuid4()
    limit = Limit(unit="requests", per="day", limit=100, remaining=99, resets_at=None)
    provider.reply = [{"type": "limits", "limits": [limit]}, *answer("Yes.")]

    response = browser.ask(chat_id, "Hello", **GROQ)

    assert [event["type"] for event in read_events(response)] == ["token", "usage", "done"]
    [turn] = browser.turns(chat_id)
    assert (turn["answer"], turn["status"]) == ("Yes.", "finished")
    assert browser.usage()["total"]["answers"] == 1
    assert browser.limits() == []
    assert "Limits of groq were not saved" in caplog.text
    assert "secret" not in caplog.text


def reach_limit(
    browser: Browser, provider: PretendProvider, chat_id: UUID, unit: str, per: str, limit: int
) -> None:
    """Ask Gemini one question too many. Only then does it tell the limit."""
    # The clock of Windows can be some milliseconds behind the one of the database. Without this,
    # the last answer could look newer than the error.
    let_time_pass(chat_id, timedelta(seconds=1))
    limits = [Limit(unit=unit, per=per, limit=limit, remaining=0, resets_at=None)]
    provider.reply = [ProviderError("rate_limited", "Quota exceeded", limits)]
    browser.ask(chat_id, "One more?", **GEMINI)
    provider.reply = answer("Yes.")


def test_a_limit_per_day_is_counted_for_gemini(sign_in, provider):
    """Gemini tells it once, and nothing after that. So the API has to count by itself."""
    browser, chat_id = sign_in(), uuid4()
    browser.ask(chat_id, "Hello", **GEMINI)
    assert browser.limits() == []

    reach_limit(browser, provider, chat_id, "requests", "day", 20)
    [(*limit, seconds)] = read_limits(browser)
    assert limit == ["requests", "day", 20, 0]
    # A day has 25 hours when the clocks are set back.
    assert 0 < seconds <= 25 * 3600

    # If Gemini answers again, for example with another key, then something must be left.
    browser.ask(chat_id, "Hello again", **GEMINI)
    assert read_limits(browser)[0][3] == 18

    let_time_pass(chat_id, timedelta(hours=25))
    assert read_limits(browser)[0][3] == 20
    for _ in range(3):
        browser.ask(chat_id, "Good morning", **GEMINI)
    assert read_limits(browser)[0][3] == 17


@pytest.mark.parametrize(("seconds", "left"), [(0, 19), (-1, 20)])
def test_a_day_of_gemini_begins_at_midnight_in_california(sign_in, provider, seconds, left):
    browser, chat_id = sign_in(), uuid4()
    reach_limit(browser, provider, chat_id, "requests", "day", 20)
    let_time_pass(chat_id, timedelta(hours=25))
    browser.ask(chat_id, "Hello", **GEMINI)
    midnight = func.date_trunc("day", func.now(), "America/Los_Angeles")
    set_time(chat_id, midnight + timedelta(seconds=seconds))

    [limit] = browser.limits()[0]["limits"]

    assert limit["remaining"] == left
    # The same in UTC, in winter and in summer.
    assert limit["resets_at"].endswith(("T08:00:00Z", "T07:00:00Z"))


@pytest.mark.parametrize(
    ("unit", "limit", "left"),
    # An answer reads 12 tokens, as in helpers.py.
    [("requests", 10, 9), ("input_tokens", 250_000, 249_988), ("input_tokens", 10, 0)],
)
def test_a_limit_per_minute_is_counted_for_gemini(sign_in, provider, unit, limit, left):
    browser, chat_id = sign_in(), uuid4()
    # The test itself needs a moment, too.
    a_minute = pytest.approx(60, abs=5)

    reach_limit(browser, provider, chat_id, unit, "minute", limit)
    assert read_limits(browser) == [(unit, "minute", limit, 0, a_minute)]

    browser.ask(chat_id, "Hello", **GEMINI)
    assert read_limits(browser) == [(unit, "minute", limit, left, a_minute)]

    let_time_pass(chat_id, timedelta(minutes=1))
    assert read_limits(browser) == [(unit, "minute", limit, limit, None)]


def test_an_error_of_gemini_does_not_name_all_limits(sign_in, provider):
    """It only names those that are reached. What is known about the others has to stay."""
    browser, chat_id = sign_in(), uuid4()
    reach_limit(browser, provider, chat_id, "requests", "day", 20)
    let_time_pass(chat_id, timedelta(hours=25))
    browser.ask(chat_id, "Good morning", **GEMINI)

    reach_limit(browser, provider, chat_id, "requests", "minute", 5)

    [minute, day] = read_limits(browser)
    assert minute[:4] == ("requests", "minute", 5, 0)
    assert day[:4] == ("requests", "day", 20, 19)


def test_a_limit_of_gemini_that_is_too_low(sign_in, provider):
    """A key gets a higher limit when it is a paid one from now on."""
    browser, chat_id = sign_in(), uuid4()
    reach_limit(browser, provider, chat_id, "requests", "day", 2)
    browser.ask(chat_id, "Hello", **GEMINI)
    browser.ask(chat_id, "Hello", **GEMINI)
    assert read_limits(browser)[0][:4] == ("requests", "day", 2, 0)

    browser.ask(chat_id, "Hello", **GEMINI)
    assert browser.limits() == []

    # With the old key, it is reached again.
    reach_limit(browser, provider, chat_id, "requests", "day", 2)
    assert read_limits(browser)[0][:4] == ("requests", "day", 2, 0)


@pytest.mark.parametrize(("unit", "per"), [("tokens", "minute"), ("requests", "month")])
def test_a_limit_of_gemini_that_cannot_be_counted(sign_in, provider, unit, per):
    browser, chat_id = sign_in(), uuid4()
    reach_limit(browser, provider, chat_id, unit, per, 1_000)
    assert browser.limits() == []

    # It does not get in the way of the others.
    reach_limit(browser, provider, chat_id, "requests", "day", 20)
    assert [limit[:4] for limit in read_limits(browser)] == [("requests", "day", 20, 0)]


def test_what_does_not_count_for_a_limit_of_gemini(sign_in, provider):
    asha, ben, chat_id = sign_in(), sign_in(), uuid4()
    reach_limit(asha, provider, chat_id, "requests", "day", 20)
    let_time_pass(chat_id, timedelta(hours=25))

    ben.ask(uuid4(), "Hello", **GEMINI)
    asha.ask(chat_id, "Hello", **GEMINI | {"model": "gemini-4-neon"})
    asha.ask(chat_id, "Hello", **GEMINI | {"provider": "openrouter"})

    assert read_limits(asha)[0][3] == 20
    assert ben.limits() == []


def test_the_latest_limits_come_first(sign_in, provider):
    browser, chat_id = sign_in(), uuid4()
    reach_limit(browser, provider, chat_id, "requests", "day", 20)
    limit = Limit(unit="requests", per="day", limit=100, remaining=99, resets_at=None)
    provider.reply = [{"type": "limits", "limits": [limit]}, *answer("Yes.")]
    browser.ask(chat_id, "Hello", **GROQ)
    # The clock of Windows stands still for some milliseconds, so both could have the same time.
    let_time_pass(chat_id, timedelta(seconds=1))
    browser.ask(chat_id, "Hello", **CLAUDE)

    models = browser.limits()

    # The numbers of Gemini are always new, because they were counted just now.
    assert [model["provider"] for model in models] == ["gemini", "anthropic", "groq"]
    moments = [datetime.fromisoformat(model["seen_at"]) for model in models]
    assert moments == sorted(moments, reverse=True)
