"""Historical identity is confirmed only by a retrieved page.

`confirmed` means a stored page excerpt contains the canonical name.
`provisional` is an unresolved identity written by the current workflow.
`legacy_unknown` is an older row whose stored name is not supported by a
retrieved page. Search snippets do not confirm identity.
"""

from __future__ import annotations


def page_supports_canonical_name(canonical_name: str, excerpts: list[str]) -> bool:
    """Return whether any page excerpt contains the stored canonical name."""
    name = " ".join(canonical_name.split())
    if len(name) < 3:
        return False
    folded = name.casefold()
    return any(folded in " ".join(excerpt.split()).casefold() for excerpt in excerpts)
