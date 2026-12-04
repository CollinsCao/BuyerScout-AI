"""URL policy rejects non-public targets without contacting the network."""

from __future__ import annotations

import pytest
from tests.network_guard import block_network as _block_network

from app.providers.errors import ProviderError
from app.providers.url_policy import ExampleDnsResolver, UrlPolicy, resolve_redirect


class ScriptedResolver:
    """Returns injected addresses and records every lookup."""

    def __init__(self, answers: dict[str, list[str]]) -> None:
        self.answers = answers
        self.calls: list[str] = []

    def resolve(self, host: str) -> list[str]:
        self.calls.append(host)
        if host not in self.answers:
            message = "name did not resolve"
            raise ProviderError(message, code="fetch_blocked")
        return list(self.answers[host])


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch, "URL policy opened a network socket")


def _policy(answers: dict[str, list[str]] | None = None) -> tuple[UrlPolicy, ScriptedResolver]:
    resolver = ScriptedResolver(answers or {})
    return UrlPolicy(resolver), resolver


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/file",
        "gopher://example.com/",
        "http://user:secret@example.com/",
        "http://example.com@127.0.0.1/",
        "http:///no-host",
        "http://",
        "http://bad host.example/",
        "http://127.0.0.1/",
        "http://localhost/",
        "http://localhost.localdomain/",
        "http://app.localhost/",
        "http://0.0.0.0/",
        "http://10.1.2.3/",
        "http://172.16.0.1/",
        "http://192.168.1.20/",
        "http://169.254.169.254/latest/meta-data/",
        "http://100.64.0.1/",
        "http://224.0.0.1/",
        "http://239.255.255.255/",
        "http://255.255.255.255/",
        "http://192.0.0.9/",
        "http://192.0.2.1/",
        "http://2130706433/",
        "http://0x7f000001/",
        "http://0177.0.0.1/",
        "http://127.1/",
        "http://[::1]/",
        "http://[::]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[::ffff:8.8.8.8]/",
        "http://[::127.0.0.1]/",
        "http://[fc00::1]/",
        "http://[fd00:ec2::254]/",
        "http://[fe80::1]/",
        "http://[ff02::1]/",
        "http://[64:ff9b::8.8.8.8]/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://www.linkedin.com/in/example",
        "http://facebook.com/",
        "http://sub.instagram.com/",
        "https://mobile.twitter.com/",
        "https://x.com/home",
        "http://" + ("a" * 2100) + ".example/",
    ],
)
def test_unsafe_urls_are_rejected(url: str) -> None:
    policy, resolver = _policy({"example.com": ["8.8.8.8"]})

    with pytest.raises(ProviderError) as captured:
        policy.validate(url)

    assert captured.value.code == "fetch_blocked"
    assert captured.value.retryable is False
    assert resolver.calls == []


def test_public_ip_literal_is_pinned_without_dns() -> None:
    policy, resolver = _policy()
    target = policy.validate("https://8.8.8.8/path")

    assert target.pinned_addresses == ["8.8.8.8"]
    assert target.host == "8.8.8.8"
    assert resolver.calls == []


def test_public_name_is_pinned_to_the_injected_resolution() -> None:
    policy, resolver = _policy({"buyer.example": ["1.1.1.1"]})
    target = policy.validate("https://buyer.example/catalog")

    assert target.pinned_addresses == ["1.1.1.1"]
    assert target.registrable_domain == "buyer.example"
    assert resolver.calls == ["buyer.example"]


def test_any_private_answer_rejects_the_name() -> None:
    policy, _resolver = _policy({"buyer.example": ["1.1.1.1", "10.0.0.8"]})

    with pytest.raises(ProviderError) as captured:
        policy.validate("https://buyer.example/catalog")

    assert captured.value.code == "fetch_blocked"


def test_a_later_resolution_is_not_trusted_from_the_first_answer() -> None:
    resolver = ScriptedResolver({"public.example": ["1.1.1.1"]})
    policy = UrlPolicy(resolver)
    first = policy.validate("https://public.example/a")
    resolver.answers["public.example"] = ["127.0.0.1"]

    with pytest.raises(ProviderError):
        policy.validate("https://public.example/b")

    assert first.pinned_addresses == ["1.1.1.1"]
    assert resolver.calls == ["public.example", "public.example"]


def test_redirect_target_is_validated_again() -> None:
    policy, _resolver = _policy({"buyer.example": ["1.1.1.1"]})
    nxt = resolve_redirect("https://buyer.example/start", "/landed")
    allowed = policy.validate(nxt)

    assert allowed.url.startswith("https://buyer.example/landed")
    with pytest.raises(ProviderError):
        policy.validate(resolve_redirect("https://buyer.example/start", "http://127.0.0.1/secret"))
    with pytest.raises(ProviderError):
        policy.validate(resolve_redirect("https://buyer.example/start", "http://169.254.169.254/"))


def test_configured_denylist_blocks_a_subdomain_before_resolution() -> None:
    policy, resolver = _policy({"jobs.example": ["1.1.1.1"]})
    denied = UrlPolicy(resolver, denylist=frozenset({"jobs.example"}))

    with pytest.raises(ProviderError):
        denied.validate("https://careers.jobs.example/opening")

    assert resolver.calls == []


def test_offline_resolver_refuses_names_outside_the_example_namespace() -> None:
    policy = UrlPolicy(ExampleDnsResolver())

    with pytest.raises(ProviderError):
        policy.validate("https://internal.corp/admin")
    target = policy.validate("https://buyer.example/catalog")

    assert target.pinned_addresses == ["8.8.8.8"]
