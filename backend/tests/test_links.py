"""Pages are fetched for the user, but never from inside the server's own network."""

import asyncio
import gzip
import socket
import ssl
import threading
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from cryptography.x509.oid import NameOID
from fastapi import Response
from fastapi.responses import RedirectResponse

from app.api import links
from app.links import addresses, download
from app.links.addresses import BadAddress, is_public, read_address
from app.links.download import read_page

PUBLIC_IP = "93.184.215.14"


@pytest.fixture
def web(pretend_server, monkeypatch):
    """Let a local server play all websites of the world.

    Names lead to `names`, or else to a public address. Everything that connects to a public
    address ends up at the local server. `visited` lists these connections.
    """
    pretend, address = pretend_server
    pretend.requests.clear()
    pretend.reply = Response("<h1>Hello</h1>", media_type="text/html")
    pretend.names, pretend.visited = {}, []
    port = int(address.rsplit(":", 1)[1])
    really_look_up, really_connect = socket.getaddrinfo, socket.create_connection

    def look_up(host: str, port: int, **options: Any) -> list[tuple]:
        # Python understands addresses such as 127.0.0.1 without asking anybody.
        if host.replace(".", "").isdigit() or ":" in host:
            return really_look_up(host, port, **options)
        found = pretend.names.get(host, [PUBLIC_IP])
        if not found:
            raise socket.gaierror("There is no such name.")
        return [(None, None, None, "", (ip, port)) for ip in found]

    def connect(target: tuple[str, int], timeout: float) -> socket.socket:
        pretend.visited.append(target)
        assert is_public(target[0])
        return really_connect(("127.0.0.1", pretend.port), timeout)

    class Socket:
        """The module, with only these two changed, and only for the code that fetches pages."""

        def __getattr__(self, name: str) -> Any:
            return {"getaddrinfo": look_up, "create_connection": connect}.get(
                name, getattr(socket, name)
            )

    pretend.port = port
    monkeypatch.setattr(addresses, "socket", Socket())
    monkeypatch.setattr(download, "socket", Socket())
    return pretend


def fetch(browser, address: str):
    return browser.post("/api/links", json={"address": address})


def code_of(response) -> tuple[int, str]:
    return response.status_code, response.json()["detail"]["code"]


def test_a_page(sign_in, web):
    browser = sign_in()
    browser.headers["Origin"] = "http://localhost:3000"
    web.reply = Response(
        "<h1>Grüße</h1>".encode("latin-1"), headers={"Content-Type": "text/html; charset=latin-1"}
    )

    response = fetch(browser, " https://Example.com/a b?q=ü#part ".replace(" b", "%20b"))
    assert response.status_code == 502  # The local server has no certificate.

    response = fetch(
        browser, " HTTP://B\N{LATIN SMALL LETTER U WITH DIAERESIS}cher.example?q=ü&a=1#part "
    )
    assert response.status_code == 200, response.text
    assert response.content == "<h1>Grüße</h1>".encode("latin-1")
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-page-address"] == "http://xn--bcher-kva.example/?q=%C3%BC&a=1"
    assert response.headers["x-page-type"] == "text/html; charset=latin-1"
    exposed = response.headers["access-control-expose-headers"]
    assert {"X-Page-Address", "X-Page-Type"} <= set(exposed.split(", "))
    assert web.visited[-1] == (PUBLIC_IP, 80)

    # The website learns nothing about the user or this app.
    headers = dict(web.requests[-1].headers)
    assert headers.pop("host") == "xn--bcher-kva.example"
    assert set(headers) == {"user-agent", "accept", "accept-encoding", "connection"}
    assert headers["user-agent"] == "Mozilla/5.0 (compatible)"


@pytest.mark.parametrize(
    "address",
    [
        "",
        "hello",
        "/etc/passwd",
        "file:///etc/passwd",
        "ftp://example.com/",
        "javascript:alert(1)",
        "http://",
        "http:///path",
        "http://user:password@example.com/",
        "http://user@example.com/",
        "http://@example.com/",
        "http://example.com:8080/",
        "http://example.com:443/",
        "https://example.com:80/",
        "http://example.com:99999/",
        "http://example.com:x/",
        "http://exa mple.com/",
        "http://example.com/a\r\nHost: other",
        "http://example.com\\@127.0.0.1/",
        "http://exam\tple.com/",
        "http://[::1",
        "http://[fe80::1%25eth0]/",
        "http://example.com/" + "x" * 3990,
        "http://example.com/" + "\N{DEVANAGARI LETTER A}" * 1000,
        # Addresses that do not belong to the public internet.
        "http://127.0.0.1/",
        "http://127.1.2.3/",
        "http://0.0.0.0/",
        "http://10.0.0.1/",
        "http://172.16.0.1/",
        "http://192.168.1.1/",
        "http://100.64.0.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://224.0.0.1/",
        "http://255.255.255.255/",
        "http://[::1]/",
        "http://[::]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[fd00:ec2::254]/",
        "https://127.0.0.1/",
    ],
)
def test_addresses_that_are_refused(sign_in, web, address):
    assert code_of(fetch(sign_in(), address)) == (400, "bad_link")
    assert web.visited == web.requests == []


@pytest.mark.parametrize(
    "ips",
    [
        ["127.0.0.1"],
        ["169.254.169.254"],
        ["::1"],
        # One public address does not make up for a private one.
        [PUBLIC_IP, "10.0.0.5"],
        ["2606:2800:21f:cb07:6820:80da:af6b:8b2c", "fe80::1%eth0"],
    ],
)
def test_a_name_that_leads_inside(sign_in, web, ips):
    web.names["inside.example"] = ips

    assert code_of(fetch(sign_in(), "http://inside.example/")) == (400, "bad_link")
    assert web.visited == web.requests == []


def test_a_name_is_looked_up_only_once(sign_in, web, monkeypatch):
    """Its owner could otherwise answer with a private address the second time."""
    asked = []

    def look_up(host: str, port: int, **_options: Any) -> list[tuple]:
        asked.append(host)
        return [(None, None, None, "", (PUBLIC_IP if len(asked) == 1 else "127.0.0.1", port))]

    module = type(addresses.socket)
    really = module.__getattr__
    monkeypatch.setattr(
        module, "__getattr__", lambda s, name: look_up if name == "getaddrinfo" else really(s, name)
    )

    assert fetch(sign_in(), "http://example.com/").status_code == 200
    assert (asked, web.visited) == (["example.com"], [(PUBLIC_IP, 80)])


@pytest.mark.parametrize(
    ("ip", "expected"),
    [
        (PUBLIC_IP, True),
        ("8.8.8.8", True),
        ("2606:2800:21f:cb07:6820:80da:af6b:8b2c", True),
        # Public addresses of IPv4 inside IPv6.
        ("::ffff:8.8.8.8", True),
        ("64:ff9b::8.8.8.8", True),
        # And private ones.
        ("::ffff:10.0.0.1", False),
        ("64:ff9b::127.0.0.1", False),
        ("64:ff9b::a9fe:a9fe", False),
        ("64:ff9b:1::8.8.8.8", False),
        ("2002:7f00:1::", False),
        ("2002:808:808::", False),
        ("2001:0:7f00:1::", False),
        ("::127.0.0.1", False),
        ("::8.8.8.8", False),
        ("fe80::1", False),
        ("fe80::1%1", False),
        ("fec0::1", False),
        ("fc00::1", False),
        ("ff02::1", False),
        ("2001:db8::1", False),
        ("0.1.2.3", False),
        ("192.0.0.1", False),
        ("192.0.2.1", False),
        ("198.18.0.1", False),
        ("240.0.0.1", False),
        ("239.1.1.1", False),
        ("nonsense", False),
    ],
)
def test_public_addresses(ip, expected):
    assert is_public(ip) is expected


def test_an_address_in_another_spelling():
    """Linux reads all of these as 127.0.0.1. What counts is where they lead."""
    for host in ("2130706433", "0x7f.1", "127.1"):
        assert read_address(f"http://{host}/").host == host
        try:
            addresses.look_up(read_address(f"http://{host}/"))
        except (BadAddress, OSError):
            continue
        pytest.fail(f"{host} was allowed.")


def test_redirects(sign_in, web):
    browser = sign_in()
    pages = {
        "/1": RedirectResponse("/2", 301),
        "/2": RedirectResponse("http://other.example/3?a=b", 302),
        "/3": RedirectResponse("4", 307),
        "/4": Response("Here", media_type="text/plain"),
    }

    async def reply(scope: Any, receive: Any, send: Any) -> None:
        await pages[scope["path"]](scope, receive, send)

    web.reply = reply

    response = fetch(browser, "http://example.com/1")

    assert (response.content, response.headers["x-page-address"]) == (
        b"Here",
        "http://other.example/4",
    )


@pytest.mark.parametrize(
    "target",
    [
        "http://127.0.0.1/",
        "http://localhost/",
        "http://[::1]/",
        "http://169.254.169.254/latest/meta-data/",
        "http://inside.example/",
        "http://example.com:8080/",
        "//10.0.0.1/",
        "file:///etc/passwd",
        "http://user:password@example.com/",
    ],
)
def test_a_redirect_that_leads_inside(sign_in, web, target):
    web.names |= {"inside.example": ["192.168.0.1"], "localhost": ["127.0.0.1", "::1"]}
    web.reply = Response(status_code=302, headers={"Location": target})

    assert code_of(fetch(sign_in(), "http://example.com/")) == (400, "bad_link")
    assert len(web.requests) == 1


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        (
            "/\u0905\u0916\u092c\u093e\u0930?q=\u00e9".encode(),
            "/%E0%A4%85%E0%A4%96%E0%A4%AC%E0%A4%BE%E0%A4%B0?q=%C3%A9",
        ),
        # This is no UTF-8, so nobody can know what it should be.
        ("/caf\u00e9".encode("latin-1"), "/caf%C3%A9"),
    ],
)
def test_a_redirect_with_letters_of_other_languages(sign_in, web, location, expected):
    async def reply(scope: Any, receive: Any, send: Any) -> None:
        response = Response("Here", media_type="text/plain")
        if scope["path"] == "/":
            response = Response(status_code=302)
            response.raw_headers.append((b"location", location))
        await response(scope, receive, send)

    web.reply = reply

    response = fetch(sign_in(), "http://example.com/")

    assert response.headers["x-page-address"] == f"http://example.com{expected}"


def test_too_many_redirects(sign_in, web):
    web.reply = RedirectResponse("/again")

    assert code_of(fetch(sign_in(), "http://example.com/")) == (502, "link_failed")
    assert len(web.requests) == 6


@pytest.mark.parametrize("status", [404, 403, 500, 304])
def test_a_page_that_fails(sign_in, web, status):
    web.reply = Response(status_code=status, media_type="text/html")

    assert code_of(fetch(sign_in(), "http://example.com/")) == (502, "link_failed")


def test_a_website_that_does_not_exist(sign_in, web):
    web.names["nowhere.example"] = []

    assert code_of(fetch(sign_in(), "http://nowhere.example/")) == (502, "link_failed")


@pytest.mark.parametrize(
    ("kind", "is_readable"),
    [
        ("text/plain", True),
        ("Text/HTML;charset=UTF-8", True),
        ("application/xhtml+xml", True),
        ("application/xml", True),
        ("application/rss+xml", True),
        ("application/json", True),
        ("application/ld+json", True),
        ("application/pdf", True),
        ("image/jpeg", False),
        ("application/zip", False),
        ("application/octet-stream", False),
        ("video/mp4", False),
        (None, False),
    ],
)
def test_what_can_be_read(sign_in, web, kind, is_readable):
    web.reply = Response(b"content", headers={"Content-Type": kind} if kind else {})

    response = fetch(sign_in(), "http://example.com/")

    if is_readable:
        assert (response.content, response.headers["x-page-type"]) == (b"content", kind)
    else:
        assert code_of(response) == (415, "link_not_readable")


def test_strange_signs_in_the_type(sign_in, web):
    headers = [(b"content-type", b"text/html; charset=\xfc\xe9")]

    async def reply(_scope: Any, _receive: Any, send: Any) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": headers})
        await send({"type": "http.response.body", "body": b"Hi"})

    web.reply = reply

    assert fetch(sign_in(), "http://example.com/").headers["x-page-type"] == "text/html; charset="


def test_packed_pages(sign_in, web):
    browser = sign_in()
    headers = {"Content-Type": "text/html", "Content-Encoding": "gzip"}
    web.reply = Response(gzip.compress(b"<h1>Hello</h1>" * 100), headers=headers)
    assert fetch(browser, "http://example.com/").content == b"<h1>Hello</h1>" * 100

    # Ten thousand bytes that become ten million.
    web.reply = Response(gzip.compress(bytes(10_000_000)), headers=headers)
    assert code_of(fetch(browser, "http://example.com/")) == (413, "link_too_large")

    for broken in (
        Response(b"not packed", headers=headers),
        Response(b"x", headers=headers | {"Content-Encoding": "br"}),
    ):
        web.reply = broken
        assert code_of(fetch(browser, "http://example.com/")) == (502, "link_failed")


def test_nothing_is_read_after_the_end_of_a_packed_page():
    """A website could go on sending, and all of that would be kept in the memory."""
    pieces = iter([gzip.compress(b"Hello"), b"and much more"])
    reply = SimpleNamespace(
        status=200,
        headers={"Content-Type": "text/html", "Content-Encoding": "gzip"},
        read=lambda _size: next(pieces),
    )
    assert read_page(reply, read_address("http://example.com/")).content == b"Hello"
    assert next(pieces) == b"and much more"


def test_the_largest_page(sign_in, web):
    browser = sign_in()
    web.reply = Response(bytes(5 * 1024 * 1024), media_type="text/plain")
    assert len(fetch(browser, "http://example.com/").content) == 5 * 1024 * 1024
    web.reply = Response(bytes(5 * 1024 * 1024 + 1), media_type="text/plain")
    assert code_of(fetch(browser, "http://example.com/")) == (413, "link_too_large")


def test_a_page_in_very_small_pieces(sign_in, web, monkeypatch):
    """They would keep the processor busy for a long time, and never become a large page."""
    monkeypatch.setattr(download, "MOST_BYTES", 2000)

    async def reply(_scope: Any, receive: Any, send: Any) -> None:
        headers = [(b"content-type", b"text/plain")]
        await send({"type": "http.response.start", "status": 200, "headers": headers})
        for _ in range(1000):
            await send({"type": "http.response.body", "body": b"x", "more_body": True})
        await send({"type": "http.response.body", "body": b""})

    web.reply = reply

    assert code_of(fetch(sign_in(), "http://example.com/")) == (413, "link_too_large")


def test_a_reader_who_does_not_read(sign_in, web, monkeypatch):
    """One user has two pages in memory at most, and not forever."""
    monkeypatch.setattr(links, "LONGEST_SENDING", 1)
    sent = []

    async def send(message: Any) -> None:
        sent.append(len(message.get("body", b"")))
        await asyncio.sleep(60 if len(sent) == 3 else 0)

    async def run() -> list[bool]:
        turn = asyncio.Semaphore(2)
        await turn.acquire()
        await turn.acquire()
        page = download.Page("http://example.com/", "text/plain", bytes(200_000))
        sending = asyncio.create_task(links.PageResponse(page, turn)({}, None, send))
        await asyncio.sleep(0.3)
        was_locked = turn.locked()
        await sending
        return [was_locked, turn.locked()]

    assert asyncio.run(run()) == [True, False]
    assert sent == [0, 65_536, 65_536]

    # A failed page does not take a place either.
    browser = sign_in()
    for _ in range(3):
        assert code_of(fetch(browser, "http://127.0.0.1/")) == (400, "bad_link")
    for _ in range(3):
        assert fetch(browser, "http://example.com/").content == b"<h1>Hello</h1>"


def test_a_page_that_never_ends(sign_in, web):
    async def reply(_scope: Any, receive: Any, send: Any) -> None:
        headers = [(b"content-type", b"text/plain")]
        await send({"type": "http.response.start", "status": 200, "headers": headers})
        for _ in range(1000):
            await send({"type": "http.response.body", "body": bytes(65_536), "more_body": True})
        await send({"type": "http.response.body", "body": b""})

    web.reply = reply

    assert code_of(fetch(sign_in(), "http://example.com/")) == (413, "link_too_large")


@pytest.mark.parametrize("part", ["nothing", "headers", "page"])
def test_a_slow_website(web, monkeypatch, part):
    """The thread that waits for it has to end as well, because there are only a few."""
    monkeypatch.setattr(download, "LONGEST_WAIT", 0.5)
    server = socket.create_server(("127.0.0.1", 0))
    web.port = server.getsockname()[1]
    start = {"nothing": b"", "headers": b"HTTP/1.1 200 OK\r\nX-Long: "}.get(
        part, b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n\r\n"
    )

    def drip() -> None:
        """Send a letter now and then, so that no single one takes too long."""
        connection, _ = server.accept()
        with connection:
            try:
                connection.sendall(start)
                for _ in range(40):
                    time.sleep(0.05)
                    if part != "nothing":
                        connection.sendall(b"x")
            except OSError:
                pass

    threading.Thread(target=drip, daemon=True).start()
    began = time.monotonic()
    with pytest.raises(TimeoutError):
        download.visit(read_address("http://example.com/"), began + 0.5)
    assert time.monotonic() - began < 1
    server.close()


def test_a_slow_answer_about_a_name(web, monkeypatch):
    monkeypatch.setattr(download, "LONGEST_WAIT", 0.3)
    monkeypatch.setattr(download, "look_up", lambda _address: time.sleep(1.5))

    began = time.monotonic()
    with pytest.raises(download.LinkError) as error:
        asyncio.run(download.fetch_page("http://example.com/", uuid4()))
    assert (error.value.code, time.monotonic() - began < 1.2) == ("failed", True)


def test_one_user_does_not_hold_up_the_links_of_others(sign_in, web, monkeypatch):
    """Not even after the time is up, because the threads can't be stopped."""
    monkeypatch.setattr(download, "LONGEST_WAIT", 0.5)
    really_look_up = download.look_up

    def look_up(address: Any) -> Any:
        if address.host == "slow.example":
            time.sleep(2)
        return really_look_up(address)

    monkeypatch.setattr(download, "look_up", look_up)
    asha, ben = sign_in(), sign_in()
    for browser in (asha, ben):
        browser.get("/api/conversations")
    waiting = [
        threading.Thread(target=fetch, args=(asha, "http://slow.example/")) for _ in range(12)
    ]
    for thread in waiting:
        thread.start()

    for _ in range(3):
        time.sleep(0.4)
        assert fetch(ben, "http://example.com/").status_code == 200
    for thread in waiting:
        thread.join()
    # The threads of this test are still asleep. The next one should find them free.
    time.sleep(2)


def test_slow_websites_do_not_hold_up_anything_else(sign_in, web, monkeypatch):
    monkeypatch.setattr(download, "LONGEST_WAIT", 1)
    monkeypatch.setattr(download, "look_up", lambda _address: time.sleep(1.5))
    browser = sign_in()
    browser.get("/api/conversations")
    waiting = [
        threading.Thread(target=fetch, args=(browser, "http://example.com/")) for _ in range(12)
    ]
    for thread in waiting:
        thread.start()
    time.sleep(0.2)

    assert browser.get("/api/conversations", timeout=0.7).status_code == 200
    for thread in waiting:
        thread.join()
    # The threads of this test are still asleep. The next one should find them free.
    time.sleep(1.5)


@pytest.mark.parametrize("name", ["example.com", "other.example"])
def test_certificates(web, monkeypatch, tmp_path, name):
    """One that nobody trusts is refused, and so is a trusted one for another name."""
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    file = tmp_path / "certificate.pem"
    file.write_bytes(
        key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
        + certificate.public_bytes(Encoding.PEM)
    )
    identity = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    identity.load_cert_chain(file)
    server = socket.create_server(("127.0.0.1", 0))
    web.port = server.getsockname()[1]

    def answer() -> None:
        while True:
            try:
                connection, _ = server.accept()
            except OSError:
                return
            try:
                with identity.wrap_socket(connection, server_side=True) as safe:
                    safe.recv(1000)
                    safe.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n\r\nSafe")
            except OSError:
                pass

    threading.Thread(target=answer, daemon=True).start()
    address = read_address("https://example.com/")
    with pytest.raises(ssl.SSLCertVerificationError):
        download.visit(address, time.monotonic() + 5)

    monkeypatch.setattr(download, "encryption", ssl.create_default_context(cafile=file))
    if name == "example.com":
        assert download.visit(address, time.monotonic() + 5).content == b"Safe"
        assert web.visited[-1] == (PUBLIC_IP, 443)
    else:
        with pytest.raises(ssl.SSLCertVerificationError):
            download.visit(address, time.monotonic() + 5)
    server.close()


def test_only_for_users(api_address, sign_in):
    browser = sign_in()
    del browser.headers["Authorization"]
    assert fetch(browser, "http://example.com/").status_code == 401
