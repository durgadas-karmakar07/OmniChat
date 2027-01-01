"""Fetches a web page for the browser, which is not allowed to read other websites itself.

The website that is visited hears nothing about the user, and nothing about this app.
"""

import asyncio
import io
import re
import socket
import ssl
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from http.client import HTTPException, HTTPResponse
from urllib.parse import urljoin
from uuid import UUID
from weakref import WeakValueDictionary

import certifi

from app.links.addresses import Address, look_up, read_address

# In seconds, for everything together: finding the server, redirects and the page itself.
LONGEST_WAIT = 10
# For one IP address. If nobody is there, some time has to be left for the next one.
LONGEST_KNOCK = 4
LARGEST_PAGE = 5 * 1024 * 1024
# For everything that one website sends: headers, signs between the pieces, and the page as it is
# packed. Without this, tiny pieces could keep the processor busy until the time is up.
MOST_BYTES = LARGEST_PAGE + 1024 * 1024
# How many threads one user can have at the same time.
MOST_PER_USER = 2
MOST_REDIRECTS = 5
REDIRECTS = (301, 302, 303, 307, 308)

# Text, HTML, XML, JSON and PDF.
READABLE = re.compile(
    r"text/.+|application/(xhtml\+xml|xml|json|pdf)|(application|image)/[\w.-]+\+(xml|json)"
)

# These threads only do this, so slow websites never hold up anything else.
threads = ThreadPoolExecutor(max_workers=6, thread_name_prefix="links")
# Who is waiting for a page right now. Python forgets a user as soon as nothing waits any more.
turns: WeakValueDictionary[UUID, asyncio.Semaphore] = WeakValueDictionary()
encryption = ssl.create_default_context(cafile=certifi.where())


class LinkError(Exception):
    """A page can't be fetched. The code says why: "failed", "too_large" or "not_readable"."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Page:
    """What was found, and where it was after all redirects."""

    address: str
    type: str
    content: bytes


async def fetch_page(text: str, user_id: UUID) -> Page:
    """Fetch a page for a user. Raises BadAddress or LinkError."""
    address = read_address(text)
    give_up_at = time.monotonic() + LONGEST_WAIT
    loop = asyncio.get_running_loop()
    turn = turns.setdefault(user_id, asyncio.Semaphore(MOST_PER_USER))
    try:
        # Looking up a name can't be interrupted, so there is this second limit around it.
        async with asyncio.timeout(LONGEST_WAIT):
            await turn.acquire()
            work = threads.submit(visit, address, give_up_at)
            # It is the turn of the next one when the thread is free, not when the time is up.
            work.add_done_callback(lambda _: loop.call_soon_threadsafe(turn.release))
            return await asyncio.wrap_future(work)
    except (OSError, HTTPException, ValueError, zlib.error):
        # The address and the reason stay out of the log. They would tell what the user reads.
        raise LinkError("failed") from None


def visit(address: Address, give_up_at: float) -> Page:
    """Follow redirects until there is a page. Every address on the way is checked."""
    for _ in range(MOST_REDIRECTS + 1):
        with open_connection(address, give_up_at) as connection:
            reply = ask(connection, address, give_up_at)
            if reply.status not in REDIRECTS:
                return read_page(reply, address)
            # A redirect can leave out the parts that stay the same.
            target = urljoin(str(address), read_location(reply))
        address = read_address(target)
    raise LinkError("failed")


def read_location(reply: HTTPResponse) -> str:
    """Read where a redirect leads to. Many websites write letters such as अ as they are."""
    location = reply.headers.get("Location", "")
    try:
        # Python takes every byte of a header for a letter of its own.
        return location.encode("latin-1").decode()
    except UnicodeError:
        return location


def time_left(give_up_at: float) -> float:
    left = give_up_at - time.monotonic()
    if left <= 0:
        raise TimeoutError
    return left


def open_connection(address: Address, give_up_at: float) -> socket.socket:
    """Connect to one of the checked IP addresses. Certificates have to fit to the name."""
    problem: OSError = TimeoutError()
    for ip in look_up(address):
        try:
            wait = min(time_left(give_up_at), LONGEST_KNOCK)
            connection = socket.create_connection((ip, address.port), wait)
        except OSError as error:
            problem = error
            continue
        if address.scheme == "http":
            return connection
        try:
            connection.settimeout(time_left(give_up_at))
            return encryption.wrap_socket(connection, server_hostname=address.host)
        except BaseException:
            connection.close()
            raise
    raise problem


class Reader(io.RawIOBase):
    """Reads from a connection, and stops when the time is up or too much has arrived.

    The time limit of a connection starts again with every piece. Without this, a server that
    sends one letter per second would keep a thread for hours.
    """

    def __init__(self, connection: socket.socket, give_up_at: float) -> None:
        self._connection = connection
        self._give_up_at = give_up_at
        self._room = MOST_BYTES

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: memoryview) -> int:
        self._connection.settimeout(time_left(self._give_up_at))
        size = self._connection.recv_into(buffer)
        self._room -= size
        if self._room < 0:
            raise LinkError("too_large")
        return size

    def makefile(self, _mode: str) -> io.BufferedReader:
        """What HTTPResponse calls to get something that it can read from."""
        return io.BufferedReader(self)


def ask(connection: socket.socket, address: Address, give_up_at: float) -> HTTPResponse:
    """Ask for the page, and read everything that comes before it."""
    lines = (
        f"GET {address.path} HTTP/1.1",
        f"Host: {address.host_in_url}",
        # Many websites turn away a visitor that does not look like a browser at all.
        "User-Agent: Mozilla/5.0 (compatible)",
        "Accept: text/html,application/xhtml+xml,application/pdf,text/*;q=0.9,*/*;q=0.5",
        "Accept-Encoding: gzip",
        "Connection: close",
    )
    connection.settimeout(time_left(give_up_at))
    connection.sendall("".join(f"{line}\r\n" for line in (*lines, "")).encode("ascii"))
    reply = HTTPResponse(Reader(connection, give_up_at), method="GET")
    reply.begin()
    return reply


def read_page(reply: HTTPResponse, address: Address) -> Page:
    """Read the page itself, if it is one that can be turned into text."""
    if not 200 <= reply.status < 300:
        raise LinkError("failed")
    # This is passed on in a header, so nothing but plain signs may be left in it.
    kind = re.sub(r"[^\x20-\x7e]", "", reply.headers.get("Content-Type", ""))[:200].strip()
    if not READABLE.fullmatch(kind.split(";")[0].strip().lower()):
        raise LinkError("not_readable")

    packing = reply.headers.get("Content-Encoding", "identity").strip().lower()
    if packing not in ("identity", "", "gzip", "x-gzip"):
        raise LinkError("failed")
    unpacker = zlib.decompressobj(zlib.MAX_WBITS | 16) if "gzip" in packing else None

    content = bytearray()
    while piece := reply.read(65_536):
        # A small packed file can hold a huge one, so never unpack more than there is room for.
        room = LARGEST_PAGE + 1 - len(content)
        content += unpacker.decompress(piece, room) if unpacker else piece
        if len(content) > LARGEST_PAGE:
            raise LinkError("too_large")
        if unpacker and unpacker.eof:
            # The page is complete. Whatever still came would only fill the memory.
            break
    return Page(str(address), kind, bytes(content))
