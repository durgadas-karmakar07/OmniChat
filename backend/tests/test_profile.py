"""Everyone can choose a name and a photo."""

import base64

import pytest

from tests.helpers import JPEG

PHOTO = "data:image/jpeg;base64," + base64.b64encode(JPEG).decode()
NOTHING = {"name": None, "photo": None}


def test_a_name_and_a_photo(sign_in):
    asha, ben = sign_in(), sign_in()
    assert asha.get("/api/profile").json() == NOTHING

    reply = asha.patch("/api/profile", json={"name": "  Asha \n Rao "})
    assert reply.json() == {"name": "Asha Rao", "photo": None}
    reply = asha.patch("/api/profile", json={"photo": PHOTO})
    assert reply.json() == asha.get("/api/profile").json() == {"name": "Asha Rao", "photo": PHOTO}
    assert ben.get("/api/profile").json() == NOTHING

    # Only what is sent changes, and nothing at all is fine too.
    assert asha.patch("/api/profile", json={}).json() == {"name": "Asha Rao", "photo": PHOTO}
    assert asha.patch("/api/profile", json={"name": None}).json() == NOTHING | {"photo": PHOTO}
    assert asha.patch("/api/profile", json={"photo": None}).json() == NOTHING


@pytest.mark.parametrize(
    "change",
    [
        {"name": ""},
        {"name": " \n "},
        {"name": "\u200b"},
        {"name": "x" * 81},
        {"photo": "SGVsbG8="},
        {"photo": "data:image/png;base64,iVBORw0KGgo="},
        {"photo": base64.b64encode(JPEG + bytes(200 * 1024)).decode()},
    ],
)
def test_what_is_refused(sign_in, change):
    browser = sign_in()

    response = browser.patch("/api/profile", json=change)

    assert (response.status_code, response.json()["detail"]["code"]) == (422, "bad_request")
    assert browser.get("/api/profile").json() == NOTHING


def test_names_from_everywhere(sign_in):
    browser = sign_in()
    for name in (
        "\N{DEVANAGARI LETTER AA}\N{DEVANAGARI LETTER SHA}\N{DEVANAGARI VOWEL SIGN AA}",
        "x" * 80,
    ):
        assert browser.patch("/api/profile", json={"name": name}).json()["name"] == name
