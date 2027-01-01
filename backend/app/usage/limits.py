"""Reads how much of a model a user may still use.

Most companies send this along with every answer, each in its own way. Some only tell it when a
limit has been reached. What is missing or makes no sense is left out.
"""

import re
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel

from app.usage.numbers import to_fields, to_list, to_number

Unit = Literal[
    "requests",
    "tokens",
    "input_tokens",
    "output_tokens",
    "project_tokens",
    # Only a company that tells about the whole account uses these two.
    "usd",
    "free_requests",
]
Period = Literal["second", "minute", "hour", "day", "week", "month"]

# Such as x-ratelimit-limit-requests. Mistral adds the period: x-ratelimit-limit-req-minute.
LIMIT_HEADER = re.compile(
    r"x-ratelimit-limit-(requests|req|tokens|project-tokens)(?:-(second|minute|hour|day|month))?"
)
# Such as 2m59.56s or 120ms.
DURATION = re.compile(r"(?:\d+(?:\.\d+)?(?:ms|[dhms]))+")
SECONDS = {"d": 86400, "h": 3600, "m": 60, "s": 1, "ms": 0.001}
# Such as "on tokens per day (TPD): Limit 200000, Used 199850, Requested 1234".
SENTENCE = re.compile(
    r"(requests|tokens) per (min|day)\w* \(\w+\): Limit (\d{1,15}), Used (\d{1,15})"
)
# Such as GenerateRequestsPerDayPerProjectPerModel-FreeTier.
QUOTA = re.compile(r"(Requests|InputTokens)\w*?Per(Minute|Day)")


class Limit(BaseModel):
    """One limit, and how much of it is left."""

    unit: Unit
    # None if the company does not say, or if this limit never starts again.
    per: Period | None
    limit: int | float
    remaining: int | float
    # When all of it is there again. None if unknown.
    resets_at: datetime | None


def to_limit(
    unit: Unit, per: Period | None, limit: Any, remaining: Any, resets_at: datetime | None = None
) -> Limit | None:
    """Put the parts of a limit together. None if the numbers make no sense."""
    limit, remaining = to_number(limit), to_number(remaining)
    # Of a limit of zero, nobody could say how many percent are used.
    if limit is None or remaining is None or limit <= 0:
        return None
    # A budget can be overdrawn. Then nothing is left, but not less than nothing.
    remaining = min(max(remaining, 0), limit)
    return Limit(unit=unit, per=per, limit=limit, remaining=remaining, resets_at=resets_at)


def tidy(limits: Iterable[Limit | None]) -> list[Limit]:
    """Leave out the gaps, and what repeats an earlier limit for the same thing."""
    found: dict[tuple[Unit, Period | None], Limit] = {}
    for limit in limits:
        if limit:
            found.setdefault((limit.unit, limit.per), limit)
    return list(found.values())


def to_moment(value: Any) -> datetime | None:
    """Read a time such as 2026-12-31T17:43:12Z."""
    try:
        moment = datetime.fromisoformat(value)
        # A strange time zone could be saved, but not be read again. UTC always can.
        return moment.astimezone(UTC) if moment.tzinfo else None
    except (TypeError, ValueError, OverflowError):
        return None


def from_now(duration: str | None) -> datetime | None:
    """Work out when a time such as 2m59.56s is over."""
    if not DURATION.fullmatch(duration or ""):
        return None
    parts = re.findall(r"([\d.]+)(ms|[dhms])", duration)
    try:
        return datetime.now(UTC) + timedelta(seconds=sum(float(n) * SECONDS[s] for n, s in parts))
    except OverflowError:
        return None


def read_claude_headers(headers: Mapping[str, str]) -> list[Limit]:
    """Read the limits of Claude, which are all per minute."""

    def read(unit: Unit) -> Limit | None:
        name = f"anthropic-ratelimit-{unit.replace('_', '-')}"
        limit, remaining = headers.get(f"{name}-limit"), headers.get(f"{name}-remaining")
        return to_limit(unit, "minute", limit, remaining, to_moment(headers.get(f"{name}-reset")))

    tokens = tidy([read("input_tokens"), read("output_tokens")])
    # "tokens" repeats the tighter one of these two, so it only matters without them.
    return tidy([read("requests"), *(tokens or [read("tokens")])])


def read_headers(headers: Mapping[str, str], requests_per: Period | None) -> list[Limit]:
    """Read the limits of the companies that use the OpenAI format.

    Tokens are always per minute there, unless a header says something else. For requests it
    depends on the company.
    """
    limits = []
    for name, limit in headers.items():
        if match := LIMIT_HEADER.fullmatch(name):
            what, per = match.groups()
            unit = {"req": "requests", "project-tokens": "project_tokens"}.get(what, what)
            remaining = headers.get(name.replace("-limit-", "-remaining-"))
            reset = headers.get(name.replace("-limit-", "-reset-"))
            per = per or (requests_per if unit == "requests" else "minute")
            limits.append(to_limit(unit, per, limit, remaining, from_now(reset)))
    return tidy(limits)


def read_refusal(message: str, details: Any) -> list[Limit]:
    """Read which limit was reached, out of the error that says so."""
    now = datetime.now(UTC)
    # After one whole period without a question, a limit is full again for certain.
    full_again = {"minute": now + timedelta(minutes=1), "day": now + timedelta(days=1)}
    limits = []

    # Groq and OpenAI write it into the message.
    for unit, per, limit, used in SENTENCE.findall(message):
        per = "minute" if per == "min" else "day"
        limits.append(to_limit(unit, per, limit, int(limit) - int(used), full_again[per]))

    # Gemini lists the limits of which nothing is left. What is used of them from now on, and
    # when they start again, is worked out in app/db/usage.py.
    for quota in list_violations(details):
        if match := find_quota(quota):
            unit = "requests" if match[1] == "Requests" else "input_tokens"
            limits.append(to_limit(unit, match[2].lower(), quota.get("quotaValue"), 0))
    return tidy(limits)


def is_not_included(details: Any) -> bool:
    """Tell whether Gemini refused a model that a key may not use at all.

    That happens on the free tier. Then all limits of the model are zero, and waiting is no use.
    """
    violations = list_violations(details)
    return bool(violations) and all(
        # Google leaves out a number that is zero.
        find_quota(quota) and to_number(quota.get("quotaValue", 0)) == 0
        for quota in violations
    )


def find_quota(violation: dict[str, Any]) -> re.Match[str] | None:
    """Find out which limit Gemini means, and for what time."""
    # Searching a very long text would take seconds, and everybody would have to wait.
    return QUOTA.search(str(violation.get("quotaId"))[:200])


def list_violations(details: Any) -> list[dict[str, Any]]:
    """List what an error of Gemini says about limits."""
    return [
        to_fields(violation)
        for detail in to_list(details)
        for violation in to_list(to_fields(detail).get("violations"))
    ]
