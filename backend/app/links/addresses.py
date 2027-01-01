"""Decides which addresses of the web this server may visit.

Users choose these addresses. Without the checks in here, they could reach what only this server
can reach: itself, other servers in its network, or the service that knows its passwords.
"""

import re
import socket
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address, IPv6Network, ip_address
from urllib.parse import quote, urlsplit

PORTS = {"http": 80, "https": 443}
# No browser is sure to open a longer one.
LONGEST_ADDRESS = 4000

# The only part of IPv6 that is given out on the public internet. Two ranges in it lead on to an
# IPv4 address (Teredo and 6to4), and the first one also holds addresses for special purposes.
PUBLIC_IPV6 = IPv6Network("2000::/3")
TUNNELS = (IPv6Network("2001::/23"), IPv6Network("2002::/16"))
# Networks without IPv4 write an IPv4 address like this, in the last 32 bits (NAT64).
NAT64 = IPv6Network("64:ff9b::/96")

# What may stay as it is in a path or a query. Everything else is written with percent signs.
SAFE = "%/:=&?~+!$,;'@()*[]"


class BadAddress(Exception):
    """This server does not visit this address."""


@dataclass(frozen=True)
class Address:
    """The address of a web page, taken apart. All of it is plain ASCII."""

    scheme: str
    host: str
    # The path together with the query, as a request has it in its first line.
    path: str

    @property
    def port(self) -> int:
        return PORTS[self.scheme]

    @property
    def host_in_url(self) -> str:
        return f"[{self.host}]" if ":" in self.host else self.host

    def __str__(self) -> str:
        return f"{self.scheme}://{self.host_in_url}{self.path}"


def read_address(text: str) -> Address:
    """Take an address apart. Anything unusual in it is refused."""
    text = text.strip()
    # Python would skip some of these without a word. What is checked must be what is visited.
    if len(text) > LONGEST_ADDRESS or re.search(r"[\x00-\x20\x7f\\]", text):
        raise BadAddress
    try:
        parts = urlsplit(text)
        host, port = parts.hostname or "", parts.port
        if ":" in host:
            host = str(IPv6Address(host))
        else:
            # Names with letters like ü have a second form that is plain ASCII.
            host = host.encode("idna").decode("ascii").lower()
    except ValueError:
        raise BadAddress from None
    if parts.scheme not in PORTS or port not in (None, *PORTS.values()):
        raise BadAddress
    if port not in (None, PORTS[parts.scheme]):
        raise BadAddress
    if "@" in parts.netloc or not re.fullmatch(r"[a-z0-9._:-]+", host):
        raise BadAddress

    path = quote(parts.path or "/", safe=SAFE)
    if parts.query:
        path += "?" + quote(parts.query, safe=SAFE)
    address = Address(parts.scheme, host, path)
    if len(str(address)) > LONGEST_ADDRESS:
        raise BadAddress
    return address


def is_public(text: str) -> bool:
    """Tell whether an IP address belongs to the public internet."""
    try:
        address = ip_address(text)
    except ValueError:
        return False  # For example with the name of a network card at the end, as in "fe80::1%2".
    if isinstance(address, IPv6Address):
        if address.ipv4_mapped:
            address = address.ipv4_mapped
        elif address in NAT64:
            address = IPv4Address(int(address) & 0xFFFFFFFF)
        elif address not in PUBLIC_IPV6 or any(address in tunnel for tunnel in TUNNELS):
            return False
    return address.is_global and not address.is_multicast and not address.is_reserved


def look_up(address: Address) -> list[str]:
    """Find the IP addresses behind a name. All of them have to be public.

    The caller connects to one of these and does not ask for the name again. The owner of a name
    could otherwise answer with a public address first, and with a private one a moment later.
    """
    found = socket.getaddrinfo(address.host, address.port, type=socket.SOCK_STREAM)
    addresses = list(dict.fromkeys(entry[4][0] for entry in found))
    if not addresses or not all(map(is_public, addresses)):
        raise BadAddress
    return addresses
