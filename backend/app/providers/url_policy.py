"""URL safety checks. The live fetcher dials the pinned address.

Hostname allowlisting is not complete SSRF protection. validate() resolves the
host through the injected resolver and rejects the URL when any address is
non-public. ValidatedTarget.pinned_addresses is the set the live transport
dials. That dial is implemented in pinned_transport.py. This module does not
open a socket.

The live fetcher must:
1. Call validate() immediately before each connection.
2. Connect to one pinned address instead of resolving the name again.
3. Use the original hostname only as the Host header and TLS server name.
4. Repeat validation for every redirect and drop the previous pin.
5. Avoid reusing a pin for a later request.

Tests inject a resolver. This module does not call the system resolver.
"""

from __future__ import annotations

import ipaddress
import socket
from typing import NoReturn, Protocol
from urllib.parse import urljoin, urlsplit

from pydantic import BaseModel, ConfigDict, Field

from app.providers.errors import ProviderError

DEFAULT_DENYLIST = frozenset(
    {
        "linkedin.com",
        "facebook.com",
        "instagram.com",
        "x.com",
        "twitter.com",
    }
)
_METADATA_HOSTS = frozenset(
    {
        "metadata.google.internal",
        "metadata.google.com",
        "instance-data",
        "instance-data.ec2.internal",
    }
)
_BLOCKED_V4 = tuple(
    ipaddress.ip_network(item)
    for item in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.0.0.0/24",
        "192.0.2.0/24",
        "192.88.99.0/24",
        "192.168.0.0/16",
        "198.18.0.0/15",
        "198.51.100.0/24",
        "203.0.113.0/24",
        "224.0.0.0/4",
        "240.0.0.0/4",
    )
)
_BLOCKED_V6 = tuple(
    ipaddress.ip_network(item)
    for item in (
        "::/128",
        "::1/128",
        "::/96",
        "::ffff:0:0/96",
        "64:ff9b::/96",
        "64:ff9b:1::/48",
        "100::/64",
        "2001::/32",
        "2001:db8::/32",
        "2002::/16",
        "fc00::/7",
        "fe80::/10",
        "ff00::/8",
    )
)
_HEX_CHARS = set("0123456789abcdefABCDEFxX.")


class DnsResolver(Protocol):
    """Resolve one hostname to IP strings. Implementations must not be cached across calls."""

    def resolve(self, host: str) -> list[str]:
        """Return every address for host."""


class ValidatedTarget(BaseModel):
    """A URL whose addresses were accepted for one connection attempt."""

    model_config = ConfigDict(extra="forbid")

    url: str
    scheme: str = Field(pattern="^https?$")
    host: str
    port: int = Field(ge=1, le=65535)
    pinned_addresses: list[str] = Field(min_length=1)
    registrable_domain: str


class SystemDnsResolver:
    """Resolve a hostname at request time. Results are not cached."""

    def resolve(self, host: str) -> list[str]:
        try:
            answers = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            message = "URL host did not resolve"
            raise ProviderError(message, code="fetch_blocked") from exc
        addresses: list[str] = []
        for answer in answers:
            sockaddr = answer[4]
            if not sockaddr:
                continue
            address = str(sockaddr[0])
            if address not in addresses:
                addresses.append(address)
        return addresses


class ExampleDnsResolver:
    """Offline resolver for reserved example names. Every other name fails closed."""

    def resolve(self, host: str) -> list[str]:
        lowered = host.lower().rstrip(".")
        if lowered == "example.com" or lowered.endswith(".example"):
            return ["8.8.8.8"]
        message = "name is not allowed for the offline resolver"
        raise ProviderError(message, code="fetch_blocked")


class UrlPolicy:
    """Reject URLs that a fetch adapter must not receive."""

    def __init__(
        self,
        resolver: DnsResolver,
        *,
        denylist: frozenset[str] | set[str] = DEFAULT_DENYLIST,
        max_url_length: int = 2048,
    ) -> None:
        self._resolver = resolver
        self.denylist = frozenset(item.lower() for item in denylist)
        self.max_url_length = max_url_length

    def validate(self, url: str) -> ValidatedTarget:
        """Accept a public http(s) URL and return the addresses to pin."""
        if len(url) > self.max_url_length or any(_unsafe_character(char) for char in url):
            _blocked("URL length or characters are not allowed")
        parts = urlsplit(url)
        scheme = parts.scheme.lower()
        if scheme not in {"http", "https"}:
            _blocked("URL scheme is not allowed")
        if parts.username is not None or parts.password is not None:
            _blocked("URL credentials are not allowed")
        host = parts.hostname
        if host is None or host.strip() == "":
            _blocked("URL host is missing")
        normalized = host.lower().rstrip(".")
        if normalized == "" or ".." in normalized or "%" in normalized:
            _blocked("URL host is malformed")
        try:
            normalized = normalized.encode("idna").decode("ascii")
        except UnicodeError:
            _blocked("URL host is malformed")
        try:
            parsed_port = parts.port
        except ValueError:
            _blocked("URL port is not allowed")
        port = parsed_port or (443 if scheme == "https" else 80)
        if _name_is_denied(normalized, self.denylist):
            _blocked("URL host is denied")
        literal = _literal_address(normalized)
        if literal is None:
            addresses = _resolve(self._resolver, normalized)
        else:
            addresses = [literal]
        pinned = [_public_address(address) for address in addresses]
        return ValidatedTarget(
            url=url,
            scheme=scheme,
            host=normalized,
            port=port,
            pinned_addresses=pinned,
            registrable_domain=_registrable_domain(normalized),
        )


def resolve_redirect(current_url: str, location: str) -> str:
    """Join a redirect and leave safety checks to validate()."""
    if location.strip() == "" or any(_unsafe_character(char) for char in location):
        _blocked("redirect target is not allowed")
    joined = urljoin(current_url, location.strip())
    scheme = urlsplit(joined).scheme.lower()
    if scheme not in {"http", "https"}:
        _blocked("redirect target is not allowed")
    return joined


def _resolve(
    resolver: DnsResolver,
    host: str,
) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    try:
        answers = resolver.resolve(host)
    except ProviderError:
        raise
    except Exception:
        _blocked("URL host did not resolve")
    if not answers:
        _blocked("URL host did not resolve")
    parsed: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    for answer in answers:
        try:
            parsed.append(ipaddress.ip_address(answer.strip()))
        except ValueError:
            _blocked("URL host resolved to an invalid address")
    return parsed


def _public_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str:
    if _is_blocked_address(address):
        _blocked("URL resolves to a non-public address")
    return str(address)


def _is_blocked_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    networks: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]
    if isinstance(address, ipaddress.IPv4Address):
        networks = _BLOCKED_V4
    else:
        networks = _BLOCKED_V6
    if any(address in network for network in networks):
        return True
    return bool(
        not address.is_global
        or address.is_multicast
        or address.is_reserved
        or address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_unspecified
    )


def _literal_address(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    if ":" in host:
        try:
            return ipaddress.ip_address(host)
        except ValueError:
            _blocked("URL host is a malformed IP address")
    if host and all(char in _HEX_CHARS for char in host):
        try:
            return _parse_ipv4_literal(host)
        except ValueError:
            _blocked("URL host is a malformed IP address")
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None


def _parse_ipv4_literal(host: str) -> ipaddress.IPv4Address:
    labels = host.split(".")
    if not 1 <= len(labels) <= 4 or any(label == "" for label in labels):
        message = "malformed IPv4 literal"
        raise ValueError(message)
    numbers = [_parse_label(label) for label in labels]
    if len(numbers) == 1:
        value = numbers[0]
    elif len(numbers) == 2:
        if numbers[0] > 0xFF:
            message = "malformed IPv4 literal"
            raise ValueError(message)
        value = (numbers[0] << 24) + numbers[1]
    elif len(numbers) == 3:
        if numbers[0] > 0xFF or numbers[1] > 0xFFFF:
            message = "malformed IPv4 literal"
            raise ValueError(message)
        value = (numbers[0] << 24) + (numbers[1] << 16) + numbers[2]
    else:
        if any(number > 0xFF for number in numbers):
            message = "malformed IPv4 literal"
            raise ValueError(message)
        value = (numbers[0] << 24) + (numbers[1] << 16) + (numbers[2] << 8) + numbers[3]
    if value > 0xFFFFFFFF:
        message = "malformed IPv4 literal"
        raise ValueError(message)
    return ipaddress.IPv4Address(value)


def _parse_label(label: str) -> int:
    lowered = label.lower()
    if lowered.startswith("0x"):
        digits = lowered[2:]
        if digits == "" or any(char not in "0123456789abcdef" for char in digits):
            message = "malformed hexadecimal label"
            raise ValueError(message)
        return int(lowered, 16)
    if len(label) > 1 and label.startswith("0"):
        if any(char not in "01234567" for char in label):
            message = "malformed octal label"
            raise ValueError(message)
        return int(label, 8)
    if not label.isdigit():
        message = "malformed numeric label"
        raise ValueError(message)
    return int(label, 10)


def _name_is_denied(host: str, denylist: frozenset[str]) -> bool:
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".localhost"):
        return True
    if host in _METADATA_HOSTS or any(host.endswith(f".{name}") for name in _METADATA_HOSTS):
        return True
    return any(host == domain or host.endswith(f".{domain}") for domain in denylist)


def _registrable_domain(host: str) -> str:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        labels = [label for label in host.split(".") if label]
        if len(labels) >= 2:
            return ".".join(labels[-2:])
        return host
    return host


def _unsafe_character(char: str) -> bool:
    return ord(char) < 32 or char.isspace() or char == "\\"


def _blocked(message: str) -> NoReturn:
    raise ProviderError(message, code="fetch_blocked")
