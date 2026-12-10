"""Deterministic page-content quality.

HTTP success and a content hash do not prove that a page has commercial
evidence. This check only decides whether the text is worth an extraction
call. It does not verify a buyer, a product, or a U.S. presence claim.
"""

from __future__ import annotations

import re
from typing import Literal

ContentQuality = Literal["substantive", "boilerplate", "insufficient"]

_COOKIE = re.compile(
    r"\b(?:we collect cookies|cookie preferences|accept all cookies|cookie notice|"
    r"this site uses cookies|manage cookies|cookies to remember)\b",
    re.IGNORECASE,
)
_NAV_LINE = re.compile(
    r"^(?:home|about|about us|products|contact|contact us|menu|search|log ?in|"
    r"sign in|privacy|privacy policy|terms|terms of use|careers|news|blog|support|"
    r"follow us|all rights reserved)(?:\s*[/|·-]\s*(?:home|about|products|contact|"
    r"privacy|terms))?$",
    re.IGNORECASE,
)


def assess_content(text: str) -> ContentQuality:
    """Classify visible text before company extraction.

    Cookie lines, short navigation lines, and repeated short lines are set
    aside. What remains is substantive when it still contains a real passage.
    A cookie or navigation page is boilerplate. Empty or tiny text is
    insufficient. Neither status is verified commercial evidence.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines and text.strip():
        lines = [text.strip()]
    boilerplate = any(_COOKIE.search(line) or _NAV_LINE.match(line) for line in lines)
    kept: list[str] = []
    seen: set[str] = set()
    for line in lines:
        if _COOKIE.search(line) or _NAV_LINE.match(line):
            continue
        key = line.casefold()
        if len(line) < 40 and key in seen:
            continue
        seen.add(key)
        kept.append(line)
    body = " ".join(kept).strip()
    if len(body) >= 40:
        return "substantive"
    if text.strip() and boilerplate:
        return "boilerplate"
    return "insufficient"
