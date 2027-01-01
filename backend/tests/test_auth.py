"""Nobody gets in without a valid token from Firebase."""

import time
from uuid import uuid4

import httpx2
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from tests.helpers import make_token

STRANGER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
AN_HOUR_AGO = int(time.time()) - 3600


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/conversations"),
        ("GET", f"/api/conversations/{uuid4()}"),
        ("DELETE", f"/api/conversations/{uuid4()}"),
        ("GET", "/api/models?provider=groq"),
        ("POST", "/api/chat/stream"),
        ("GET", "/api/usage/summary?from=2026-12-01&to=2026-12-31&timezone=UTC"),
        ("GET", "/api/usage/limits"),
        ("GET", "/api/usage/account?provider=deepseek"),
        ("GET", "/api/rates"),
    ],
)
def test_every_part_of_the_api_needs_a_token(api_address, method, path):
    response = httpx2.request(method, api_address + path, headers={"X-Provider-Key": "some-key"})

    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "signed_out"


@pytest.mark.parametrize(
    "token",
    [
        pytest.param("not-a-token", id="nonsense"),
        pytest.param(make_token(exp=AN_HOUR_AGO, iat=AN_HOUR_AGO - 3600), id="expired"),
        pytest.param(make_token(key=STRANGER_KEY), id="signed by someone else"),
        pytest.param(make_token(aud="another-project"), id="for another project"),
        pytest.param(
            make_token(iss="https://securetoken.google.com/another-project"),
            id="from another project",
        ),
        pytest.param(
            jwt.encode(jwt.decode(make_token(), options={"verify_signature": False}), None, "none"),
            id="not signed at all",
        ),
    ],
)
def test_a_wrong_token_is_refused(api_address, token):
    headers = {"Authorization": f"Bearer {token}"}

    response = httpx2.get(f"{api_address}/api/conversations", headers=headers)

    assert response.status_code == 401


def test_a_valid_token_is_accepted_every_time(sign_in):
    browser = sign_in()

    assert browser.get("/api/conversations").status_code == 200
    assert browser.get("/api/conversations").status_code == 200


def test_the_health_check_is_open_to_everyone(api_address):
    assert httpx2.get(f"{api_address}/health").json() == {"status": "ok"}
