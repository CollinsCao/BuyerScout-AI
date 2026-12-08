"""Registrable domains from a vendored public-suffix snapshot.

The snapshot is the publicsuffix.org list identified in the file header.
Nothing in this module downloads a list. To update it, download
https://publicsuffix.org/list/public_suffix_list.dat, replace
app/workflow/public_suffix_list.dat, and change the version assertions in
tests/test_domains.py to the new VERSION and COMMIT lines. Reserved `.example`
hosts are not
ICANN suffixes in that snapshot. The default rule keeps each of them distinct.
A company without a registrable domain merges only with another domain-less
company whose normalized name is exactly the same.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from typing import Literal
from urllib.parse import urlsplit

_LEGAL_SUFFIXES = frozenset({"inc", "llc", "corp", "ltd", "co"})
SuffixSection = Literal["icann", "private", "default"]


@dataclass(frozen=True)
class SuffixRule:
    """One parsed rule and the section it came from."""

    labels: tuple[str, ...]
    exception: bool
    section: SuffixSection


@dataclass(frozen=True)
class SuffixSnapshot:
    """The packaged list and its published version."""

    version: str
    commit: str
    rules: tuple[SuffixRule, ...]
    by_tail: dict[str, tuple[SuffixRule, ...]]


def load_suffix_snapshot() -> SuffixSnapshot:
    """Read the packaged snapshot. This does not use the network."""
    text = files("app.workflow").joinpath("public_suffix_list.dat").read_text(encoding="utf-8")
    version = ""
    commit = ""
    section: SuffixSection = "icann"
    rules: list[SuffixRule] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("// VERSION:"):
            version = line.removeprefix("// VERSION:").strip()
        elif line.startswith("// COMMIT:"):
            commit = line.removeprefix("// COMMIT:").strip()
        elif "BEGIN PRIVATE DOMAINS" in line:
            section = "private"
        elif "BEGIN ICANN DOMAINS" in line:
            section = "icann"
        elif not line or line.startswith("//"):
            continue
        else:
            rules.append(_parse_rule(line.lower(), section))
    if not version or not commit:
        message = "public suffix snapshot is missing its version header"
        raise RuntimeError(message)
    grouped: dict[str, list[SuffixRule]] = {}
    for rule in rules:
        grouped.setdefault(rule.labels[-1], []).append(rule)
    return SuffixSnapshot(
        version=version,
        commit=commit,
        rules=tuple(rules),
        by_tail={tail: tuple(items) for tail, items in grouped.items()},
    )


def registrable_domain(host: str, rules: tuple[SuffixRule, ...] | None = None) -> str | None:
    """Return the registrable domain, or None when the host is a suffix or a label."""
    labels = _labels(host)
    if labels is None or len(labels) < 2:
        return None
    suffix = _public_suffix(labels, rules)
    if len(labels) <= len(suffix):
        return None
    return ".".join(labels[-(len(suffix) + 1) :])


def suffix_section(host: str) -> SuffixSection:
    """Return whether the prevailing rule is ICANN, private, or the default rule."""
    labels = _labels(host)
    if labels is None:
        return "default"
    return _prevailing(labels, None)[1]


def host_of(url: str) -> str | None:
    """Return the hostname of an http(s) URL."""
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or parts.hostname is None:
        return None
    return parts.hostname.lower().rstrip(".")


def company_key(domain: str | None, name: str, url: str) -> str:
    """Group by registrable domain. Without one, require an exact normalized name."""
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


def _parse_rule(line: str, section: SuffixSection) -> SuffixRule:
    exception = line.startswith("!")
    body = line[1:] if exception else line
    return SuffixRule(labels=tuple(body.split(".")), exception=exception, section=section)


def _labels(host: str) -> tuple[str, ...] | None:
    normalized = host.strip().lower().rstrip(".")
    if not normalized or any(separator in normalized for separator in "/@:"):
        return None
    try:
        ipaddress.ip_address(normalized)
    except ValueError:
        pass
    else:
        return None
    labels = tuple(normalized.split("."))
    if any(label == "" for label in labels):
        return None
    return labels


def _public_suffix(
    labels: tuple[str, ...],
    rules: tuple[SuffixRule, ...] | None,
) -> tuple[str, ...]:
    rule, _section = _prevailing(labels, rules)
    if rule is None:
        return labels[-1:]
    if rule.exception:
        return rule.labels[1:] or labels[-1:]
    if "*" in rule.labels:
        offset = len(labels) - len(rule.labels)
        return labels[offset:]
    return rule.labels


def _prevailing(
    labels: tuple[str, ...],
    rules: tuple[SuffixRule, ...] | None,
) -> tuple[SuffixRule | None, SuffixSection]:
    best: SuffixRule | None = None
    selected = _rules_for(labels) if rules is None else rules
    for rule in selected:
        if not _matches(rule, labels):
            continue
        if best is None or len(rule.labels) > len(best.labels):
            best = rule
        elif len(rule.labels) == len(best.labels) and rule.exception and not best.exception:
            best = rule
    if best is None:
        return None, "default"
    return best, best.section


def _matches(rule: SuffixRule, labels: tuple[str, ...]) -> bool:
    if len(labels) < len(rule.labels):
        return False
    if rule.exception and len(labels) != len(rule.labels):
        return False
    offset = len(labels) - len(rule.labels)
    for index, expected in enumerate(rule.labels):
        if expected == "*":
            continue
        if labels[offset + index] != expected:
            return False
    return True


@lru_cache(maxsize=1)
def _snapshot() -> SuffixSnapshot:
    return load_suffix_snapshot()


def _rules_for(labels: tuple[str, ...]) -> tuple[SuffixRule, ...]:
    snapshot = _snapshot()
    return snapshot.by_tail.get(labels[-1], ())
