"""Registrable-domain resolution stays offline and does not merge similar names."""

from __future__ import annotations

from app.workflow.domains import (
    SuffixRule,
    company_key,
    load_suffix_snapshot,
    normalized_name,
    registrable_domain,
    suffix_section,
)

_SAMPLE = (
    SuffixRule(("com",), False, "icann"),
    SuffixRule(("co", "uk"), False, "icann"),
    SuffixRule(("*", "ck"), False, "icann"),
    SuffixRule(("www", "ck"), True, "icann"),
)


def test_registrable_domain_normalizes_hosts_and_multi_part_suffixes() -> None:
    assert registrable_domain("WWW.Buyer.Example", _SAMPLE) == "buyer.example"
    assert registrable_domain("shop.buyer.example", _SAMPLE) == "buyer.example"
    assert registrable_domain("shop.example.co.uk", _SAMPLE) == "example.co.uk"
    assert registrable_domain("buyer.invalid", _SAMPLE) == "buyer.invalid"
    assert registrable_domain("127.0.0.1", _SAMPLE) is None


def test_wildcard_and_exception_rules() -> None:
    assert registrable_domain("www.ck", _SAMPLE) == "www.ck"
    assert registrable_domain("foo.ck", _SAMPLE) is None
    assert registrable_domain("bar.foo.ck", _SAMPLE) == "bar.foo.ck"


def test_packaged_snapshot_is_versioned_and_offline() -> None:
    snapshot = load_suffix_snapshot()

    assert snapshot.version == "2026-12-05_15-43-10_UTC"
    assert snapshot.commit == "e371ced15b1b762f8665f8c7e966cf57f8eb9819"
    assert registrable_domain("shop.example.co.uk") == "example.co.uk"
    assert suffix_section("shop.example.co.uk") == "icann"
    assert registrable_domain("www.buyer.example") == "buyer.example"
    assert suffix_section("buyer.example") == "default"
    assert registrable_domain("www.ck") == "www.ck"
    assert registrable_domain("bar.foo.ck") == "bar.foo.ck"
    assert registrable_domain("shop.example.com.au") == "example.com.au"
    assert registrable_domain("shop.example.co.jp") == "example.co.jp"
    assert registrable_domain("app.github.io") == "app.github.io"
    assert registrable_domain("bucket.s3.amazonaws.com") == "bucket.s3.amazonaws.com"
    assert company_key(
        registrable_domain("north.github.io"),
        "Shared Host",
        "https://north.github.io/",
    ) != company_key(
        registrable_domain("south.github.io"),
        "Shared Host",
        "https://south.github.io/",
    )


def test_private_suffixes_do_not_merge_unrelated_hosts() -> None:
    left = registrable_domain("north.blogspot.com")
    right = registrable_domain("south.blogspot.com")

    assert suffix_section("north.blogspot.com") == "private"
    assert left == "north.blogspot.com"
    assert right == "south.blogspot.com"
    assert company_key(left, "Same Name", "https://north.blogspot.com") != company_key(
        right,
        "Same Name",
        "https://south.blogspot.com",
    )


def test_company_identity_uses_the_domain_before_the_name() -> None:
    same = company_key("buyer.example", "Harbor Appliance", "https://buyer.example/a")
    other_path = company_key("buyer.example", "Different Name", "https://buyer.example/b?q=1")
    similar = company_key("other.example", "Harbor Appliance", "https://other.example/")

    assert same == other_path
    assert same != similar


def test_unknown_domains_merge_only_on_an_exact_normalized_name() -> None:
    left = company_key(None, "Harbor Appliance, Inc.", "https://one.invalid/a")
    right = company_key(None, "harbor appliance llc", "https://two.invalid/b")
    different = company_key(None, "Harbor Appliance Imports", "https://three.invalid/")
    separate_hosts = company_key(
        registrable_domain("one.invalid"),
        "Harbor Appliance",
        "https://one.invalid/a",
    )
    other_host = company_key(
        registrable_domain("two.invalid"),
        "Harbor Appliance",
        "https://two.invalid/b",
    )

    assert normalized_name("Harbor Appliance, Inc.") == "harbor appliance"
    assert left == right
    assert left != different
    assert separate_hosts != other_host
