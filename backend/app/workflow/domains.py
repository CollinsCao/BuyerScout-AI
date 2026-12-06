"""Registrable-domain resolution using a checked-in public-suffix snapshot."""

from __future__ import annotations

from importlib.resources import files
from urllib.parse import urlsplit

_LEGAL_SUFFIXES = frozenset({"inc", "llc", "corp", "ltd", "co"})


def load_suffix_rules() -> tuple[str, ...]:
    """Read the packaged suffix snapshot. This does not use the network."""
    text = files("app.workflow").joinpath("public_suffixes.dat").read_text(encoding="utf-8")
    rules = [
        line.strip().lower()
        for line in text.splitlines()
        if line.strip() and not line.startswith("//")
    ]
    return tuple(rules)


def registrable_domain(host: str, rules: tuple[str, ...] | None = None) -> str | None:
    """Return the registrable domain, or None when no suffix rule matches."""
    normalized = host.strip().lower().rstrip(".")
    if not normalized or ":" in normalized or any(separator in normalized for separator in "/@"):
        return None
    labels = normalized.split(".")
    if any(label == "" for label in labels):
        return None
    suffix = _public_suffix(labels, rules or load_suffix_rules())
    if suffix is None:
        return None
    suffix_labels = suffix.split(".")
    if len(labels) <= len(suffix_labels):
        return None
    registrable = labels[-(len(suffix_labels) + 1) :]
    return ".".join(registrable)


def host_of(url: str) -> str | None:
    """Return the hostname of an http(s) URL."""
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or parts.hostname is None:
        return None
    return parts.hostname.lower().rstrip(".")


def company_key(domain: str | None, name: str, url: str) -> str:
    """Group by registrable domain. Without a domain, use the exact normalized name."""
    if domain:
        return f"domain:{domain}"
    folded = normalized_name(name)
    if folded:
        return f"name:{folded}"
    return f"url:{url}"


def normalized_name(value: str) -> str:
    """Normalize a company name for the exact-name fallback."""
    characters = [character.lower() if character.isalnum() else " " for character in value]
    parts = [part for part in "".join(characters).split() if part not in _LEGAL_SUFFIXES]
    return " ".join(parts)


def _public_suffix(labels: list[str], rules: tuple[str, ...]) -> str | None:
    host = ".".join(labels)
    exception: str | None = None
    normal: str | None = None
    wildcard: str | None = None
    for rule in rules:
        if rule.startswith("!"):
            candidate = rule[1:]
            if host == candidate or host.endswith("." + candidate):
                if exception is None or candidate.count(".") > exception.count("."):
                    exception = candidate
            continue
        if rule.startswith("*."):
            rest = rule[2:]
            if host == rest or host.endswith("." + rest):
                if wildcard is None or rest.count(".") > wildcard.count("."):
                    wildcard = rest
            continue
        if host == rule or host.endswith("." + rule):
            if normal is None or rule.count(".") > normal.count("."):
                normal = rule
    if exception is not None:
        parent = exception.split(".", 1)[1] if "." in exception else None
        return parent
    if wildcard is not None and (normal is None or wildcard.count(".") >= normal.count(".")):
        return wildcard
    return normal
