"""A small robots.txt reader for the BuyerScout user agent.

A group that names this agent is used instead of `*`. The longest matching
Allow or Disallow rule wins. An empty Disallow does not block a path. This
parser does not fetch a URL.
"""

from __future__ import annotations

import re

_AGENT = "buyerscoutai"


def robots_allows(body: str, path: str, agent: str = _AGENT) -> bool:
    """Return whether `agent` may fetch `path`."""
    groups = _groups(body)
    selected = groups.get(agent.casefold())
    if not selected:
        selected = groups.get("*", [])
    best = -1
    allowed = True
    for directive, rule in selected:
        if directive == "disallow" and rule == "":
            continue
        if not _matches(rule, path):
            continue
        length = len(rule.removesuffix("$"))
        if length >= best:
            best = length
            allowed = directive == "allow"
    return allowed


def _groups(body: str) -> dict[str, list[tuple[str, str]]]:
    groups: dict[str, list[tuple[str, str]]] = {}
    agents: list[str] = []
    started = False
    for raw in body.splitlines():
        line = raw.split("#", 1)[0].strip()
        if line == "" or ":" not in line:
            continue
        field, value = line.split(":", 1)
        name = field.strip().casefold()
        text = value.strip()
        if name == "user-agent":
            if started:
                agents = []
                started = False
            token = text.casefold()
            agents.append(token)
            groups.setdefault(token, [])
            continue
        if name not in {"allow", "disallow"}:
            if started:
                agents = []
                started = False
            continue
        started = True
        for token in agents:
            groups.setdefault(token, []).append((name, text))
    return groups


def _matches(rule: str, path: str) -> bool:
    if rule == "":
        return False
    end = rule.endswith("$")
    body = rule[:-1] if end else rule
    pattern = "".join(".*" if char == "*" else re.escape(char) for char in body)
    if end:
        pattern += "$"
    try:
        return re.match(pattern, path) is not None
    except re.error:
        return False
