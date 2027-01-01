"""Exchange rates come from a service on the web. Without it, the last known ones are used."""

import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi import Response
from fastapi.responses import JSONResponse

from app.usage import rates


@pytest.fixture
def service(pretend_server, monkeypatch):
    """Let a local server play the service. The API has not asked it for anything yet."""
    pretend, address = pretend_server
    pretend.requests.clear()
    monkeypatch.setattr(rates, "SERVICE_URL", f"{address}/rates")
    monkeypatch.setattr(rates, "newest", rates.newest)
    monkeypatch.setattr(rates, "ask_again_at", 0.0)
    return pretend


def rate(currency: Any, value: Any, **changes: Any) -> dict[str, Any]:
    return {"date": "2027-01-01", "base": "USD", "quote": currency, "rate": value} | changes


async def slow_reply(scope: Any, receive: Any, send: Any) -> None:
    await asyncio.sleep(1)
    await JSONResponse([rate("INR", 1)])(scope, receive, send)


async def dripping_reply(scope: Any, receive: Any, send: Any) -> None:
    """Send a little all the time, so that no single piece takes too long."""
    await send({"type": "http.response.start", "status": 200, "headers": []})
    for _ in range(40):
        await send({"type": "http.response.body", "body": b" ", "more_body": True})
        await asyncio.sleep(0.05)
    await send({"type": "http.response.body", "body": json.dumps([rate("INR", 1)]).encode()})


def test_new_rates(sign_in, service):
    browser, stored = sign_in(), rates.newest.per_usd
    service.reply = JSONResponse(
        [
            rate("INR", 95.5),
            rate("EUR", 0.9, date="2026-12-30"),
            # Neither of these is money that people pay with.
            rate("BTC", 0.00002),
            rate("XAU", 0.0003),
            rate("XDR", 0.7),
            # And these make no sense.
            rate("GBP", 5, base="EUR"),
            rate("JPY", 0),
            rate("CHF", "NaN"),
            "CAD",
        ]
    )

    with ThreadPoolExecutor() as pool:
        answers = [pool.submit(browser.get, "/api/rates") for _ in range(5)]

    for answer in answers:
        assert answer.result().json() == {
            "date": "2027-01-01",
            "per_usd": stored | {"INR": 95.5, "EUR": 0.9},
        }
    # The service was asked only once, and it did not hear anything about the user.
    [request] = service.requests
    assert request.url.query == "base=USD"
    assert set(request.headers) <= {"host", "user-agent", "accept-encoding", "connection"}


@pytest.mark.parametrize(
    "reply",
    [
        pytest.param(JSONResponse([rate("INR", 1)], 503), id="an error"),
        pytest.param(slow_reply, id="a slow answer"),
        pytest.param(dripping_reply, id="an answer in tiny pieces"),
        pytest.param(Response("<h1>Hello</h1>"), id="a web page"),
        pytest.param(Response("[" * 100_000), id="broken"),
        pytest.param(JSONResponse([]), id="nothing"),
        pytest.param(JSONResponse({"rates": {"INR": 1}}), id="another format"),
        pytest.param(JSONResponse([rate(["INR"], 1)]), id="a strange currency"),
        pytest.param(JSONResponse([rate("INR", 1, date="soon")]), id="a strange date"),
    ],
)
def test_when_the_service_fails(sign_in, service, monkeypatch, reply):
    browser, stored = sign_in(), rates.newest
    monkeypatch.setattr(rates, "LONGEST_WAIT", 0.3)
    service.reply = reply

    for _ in range(2):
        response = browser.get("/api/rates")
        assert response.status_code == 200
        assert response.elapsed.total_seconds() < 0.9
        assert response.json() == stored.model_dump(mode="json")

    # It gets some time to recover before the next request.
    assert len(service.requests) == 1


def test_nothing_waits_for_an_answer_in_tiny_pieces(service, monkeypatch):
    """The thread that reads it has to end, because the server only has a few."""
    monkeypatch.setattr(rates, "LONGEST_WAIT", 0.3)
    service.reply = dripping_reply

    began = time.monotonic()
    with pytest.raises(TimeoutError):
        rates.ask_service()
    assert time.monotonic() - began < 1


def test_the_last_known_rates_stay_when_the_service_fails_later(sign_in, service, monkeypatch):
    browser = sign_in()
    service.reply = JSONResponse([rate("INR", 95.5)])
    browser.get("/api/rates")
    service.reply = JSONResponse([], 503)
    monkeypatch.setattr(rates, "ask_again_at", 0.0)

    assert browser.get("/api/rates").json()["per_usd"]["INR"] == 95.5
    assert len(service.requests) == 2


def test_the_stored_rates_are_only_for_real_money():
    stored = rates.newest.per_usd

    assert stored["USD"] == 1
    assert {"INR", "EUR", "GBP", "JPY", "AED", "CNY", "SAR", "SGD", "AUD", "CAD"} < set(stored)
    assert not {"BTC", "ETH", "USDT", "XAU", "XAG", "XDR"} & set(stored)
