"""Chats are saved, and only their owner can see them."""

import time
from uuid import uuid4

import httpx2
import pytest

from app.llm.base import ProviderError
from tests.helpers import answer, read_events, token


def test_a_chat_is_saved(sign_in, provider):
    browser, chat_id = sign_in(), uuid4()
    provider.reply = answer("Paris", ", of course.")

    response = browser.ask(chat_id, "What is the  capital of France, please?")

    assert [event["type"] for event in read_events(response)] == ["token", "token", "usage", "done"]
    assert browser.chats() == [
        {
            "id": str(chat_id),
            "title": "What is the capital of France,",
            # Nobody knows the price of this model.
            "cost_usd": None,
            "estimated": True,
        }
    ]
    [turn] = browser.turns(chat_id)
    assert turn.pop("id")
    assert turn == {
        "question": "What is the  capital of France, please?",
        "attachments": [],
        "answer": "Paris, of course.",
        "provider": "groq",
        "model": "demo-1",
        "model_name": "Demo One",
        "answered_by": None,
        "status": "finished",
        "problem": None,
        "input_tokens": 12,
        "output_tokens": 3,
        "cost_usd": None,
        "estimated": False,
    }


def test_the_model_hears_what_was_said_before(sign_in, provider):
    browser, chat_id = sign_in(), uuid4()
    provider.reply = answer("Hello Asha.")
    browser.ask(chat_id, "I am Asha.")

    browser.ask(chat_id, "What is my name?")

    assert provider.last_messages == [
        {"role": "user", "content": "I am Asha."},
        {"role": "assistant", "content": "Hello Asha."},
        {"role": "user", "content": "What is my name?"},
    ]
    assert [turn["question"] for turn in browser.turns(chat_id)] == [
        "I am Asha.",
        "What is my name?",
    ]


def test_the_chat_used_last_comes_first(sign_in, provider):
    browser, first, second = sign_in(), uuid4(), uuid4()
    browser.ask(first, "First chat")
    browser.ask(second, "Second chat")
    assert [chat["title"] for chat in browser.chats()] == ["Second chat", "First chat"]

    browser.ask(first, "One more question")

    assert [chat["title"] for chat in browser.chats()] == ["First chat", "Second chat"]


def test_trying_again_replaces_the_answer(sign_in, provider):
    browser, chat_id, question_id = sign_in(), uuid4(), uuid4()
    provider.reply = answer("A first try.")
    browser.ask(chat_id, "Write a slogan.", question_id)
    provider.reply = answer("A better one.")

    browser.ask(chat_id, "Write a slogan.", question_id)

    assert provider.last_messages == [{"role": "user", "content": "Write a slogan."}]
    [turn] = browser.turns(chat_id)
    assert turn["answer"] == "A better one."


def test_other_users_cannot_reach_a_chat(sign_in, provider):
    asha, ben, chat_id, question_id = sign_in(), sign_in(), uuid4(), uuid4()
    provider.reply = answer("Your secret is safe.")
    asha.ask(chat_id, "This is a secret.", question_id)

    assert ben.chats() == []
    assert ben.get(f"/api/conversations/{chat_id}").status_code == 404
    assert ben.delete(f"/api/conversations/{chat_id}").status_code == 404
    provider.last_messages = []
    assert ben.ask(chat_id, "What is the secret?").status_code == 404
    assert ben.ask(chat_id, "What is the secret?", question_id).status_code == 404

    assert provider.last_messages == []
    [turn] = asha.turns(chat_id)
    assert turn["answer"] == "Your secret is safe."


@pytest.mark.parametrize("is_own", [True, False])
@pytest.mark.parametrize("is_edit", [True, False])
def test_a_question_of_another_chat(sign_in, provider, is_own, is_edit):
    asha, chat_id, question_id = sign_in(), uuid4(), uuid4()
    asha.ask(chat_id, "One", question_id)
    browser = asha if is_own else sign_in()
    chats_before = browser.chats()
    file = browser.add()

    response = browser.ask(uuid4(), "Two", question_id, is_edit=is_edit, attachment_ids=[file])

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "chat_not_found"
    # Nothing of this was saved, so the file can still be sent.
    assert browser.chats() == chats_before
    assert browser.delete(f"/api/attachments/{file}").status_code == 204
    assert [turn["question"] for turn in asha.turns(chat_id)] == ["One"]


def test_a_chat_can_be_deleted(sign_in, provider):
    browser, deleted, kept = sign_in(), uuid4(), uuid4()
    browser.ask(deleted, "Delete this")
    browser.ask(kept, "Keep this")

    assert browser.delete(f"/api/conversations/{deleted}").status_code == 204

    assert [chat["title"] for chat in browser.chats()] == ["Keep this"]
    assert browser.get(f"/api/conversations/{deleted}").status_code == 404
    assert browser.delete(f"/api/conversations/{deleted}").status_code == 404


def test_a_refused_question_is_kept(sign_in, provider):
    browser, chat_id = sign_in(), uuid4()
    provider.reply = [ProviderError("invalid_key", "Wrong key")]

    response = browser.ask(chat_id, "Are you there?")

    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "invalid_key"
    [turn] = browser.turns(chat_id)
    assert (turn["status"], turn["problem"], turn["answer"]) == ("failed", "invalid_key", "")

    # The next question goes out together with the one that never got an answer.
    provider.reply = answer("Yes.")
    browser.ask(chat_id, "Hello?")
    assert provider.last_messages == [{"role": "user", "content": "Are you there?\n\nHello?"}]


def test_half_an_answer_is_saved_when_the_provider_fails(sign_in, provider):
    browser, chat_id = sign_in(), uuid4()
    provider.reply = [token("Once upon a"), ProviderError("rate_limited", "Slow down")]

    response = browser.ask(chat_id, "Tell me a story.")

    assert read_events(response)[-1] == {
        "type": "error",
        "code": "rate_limited",
        "message": "Slow down",
    }
    [turn] = browser.turns(chat_id)
    assert (turn["status"], turn["problem"]) == ("failed", "rate_limited")
    assert turn["answer"] == "Once upon a"


def test_half_an_answer_is_saved_when_the_browser_leaves(sign_in, provider):
    browser, chat_id = sign_in(), uuid4()
    provider.reply = [token("Once upon a"), 20.0, token(" time")]

    browser.ask(chat_id, "Tell me a story.", leave=True)

    # The server notices it a moment later.
    give_up_at = time.monotonic() + 5
    while (turn := browser.turns(chat_id)[0])["status"] == "writing":
        assert time.monotonic() < give_up_at, "The answer was not saved"
        time.sleep(0.05)
    assert (turn["status"], turn["answer"]) == ("stopped", "Once upon a")


def test_nothing_is_kept_of_an_answer_that_ends_in_a_refusal(sign_in, provider):
    browser, chat_id = sign_in(), uuid4()
    provider.reply = answer("Well, first you", reason="refused")

    browser.ask(chat_id, "Something harmful")

    [turn] = browser.turns(chat_id)
    assert (turn["status"], turn["answer"]) == ("refused", "")


def test_only_the_answer_itself_is_saved(sign_in, provider):
    browser, chat_id = sign_in(), uuid4()
    provider.reply = answer("<think>The user\nis ", "polite.</think>\n\n", "Good\0 morning!\n")

    browser.ask(chat_id, "Good\0 morning")

    [turn] = browser.turns(chat_id)
    assert (turn["question"], turn["answer"]) == ("Good morning", "Good morning!\n")


def test_an_emoji_can_arrive_in_two_halves(sign_in, provider):
    """The database refuses half an emoji. Without help, the whole answer would be lost."""
    browser, chat_id = sign_in(), uuid4()
    provider.reply = answer("Good \ud83d", "\ude00 morning \ud83d")

    response = browser.ask(chat_id, "Good morning")

    assert read_events(response)[-1]["type"] == "done"
    [turn] = browser.turns(chat_id)
    # The other half of the last one never came. This is the sign for a letter that is broken.
    assert turn["answer"] == "Good \N{GRINNING FACE} morning \N{REPLACEMENT CHARACTER}"
    assert (turn["status"], browser.usage()["total"]["answers"]) == ("finished", 1)


def test_half_an_emoji_in_a_question(sign_in, provider):
    """It is left over when another app cuts off a text in the middle of an emoji."""
    browser, chat_id = sign_in(), uuid4()

    response = browser.ask(chat_id, "Good morning \ud83d", model_name="Demo \ud83d")

    assert read_events(response)[-1]["type"] == "done"
    [turn] = browser.turns(chat_id)
    repaired = "Good morning \N{REPLACEMENT CHARACTER}"
    assert turn["question"] == provider.last_messages[-1]["content"] == repaired


@pytest.mark.parametrize("field", ["model", "model_name"])
def test_a_name_that_is_too_long(sign_in, provider, field):
    browser = sign_in()

    assert browser.ask(uuid4(), "Hello", **{field: "x" * 301}).status_code == 422
    assert browser.chats() == []
    assert browser.ask(uuid4(), "Hello", **{field: "x" * 300}).status_code == 200


def test_the_website_may_send_these_requests(api_address):
    """Browsers ask for permission first, because the website has another address."""
    for method in ("GET", "POST", "PATCH", "DELETE"):
        response = httpx2.options(
            f"{api_address}/api/conversations",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": method,
                "Access-Control-Request-Headers": "authorization,content-type,x-provider-key",
            },
        )
        assert response.status_code == 200, method
