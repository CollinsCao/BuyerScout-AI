"""Registrable-domain resolution stays offline and does not merge similar names."""

from __future__ import annotations

from app.workflow.domains import company_key, normalized_name, registrable_domain


def test_registrable_domain_normalizes_hosts_and_multi_part_suffixes() -> None:
    rules = ("com", "co.uk", "example")

    assert registrable_domain("WWW.Buyer.Example", rules) == "buyer.example"
    assert registrable_domain("shop.buyer.example", rules) == "buyer.example"
    assert registrable_domain("shop.example.co.uk", rules) == "example.co.uk"
    assert registrable_domain("buyer.invalid", rules) is None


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

    assert normalized_name("Harbor Appliance, Inc.") == "harbor appliance"
    assert left == right
    assert left != different
