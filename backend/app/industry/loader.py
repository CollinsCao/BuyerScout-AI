"""Load and validate industry packs. The loader has no industry branch."""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import ValidationError

from app.domain.contracts import IndustryPack


def default_industry_pack_dir() -> Path:
    """Find config/industries by walking parents, or use an explicit override."""
    override = os.getenv("BUYERSCOUT_INDUSTRY_PACK_DIR")
    if override:
        return Path(override)
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "config" / "industries"
        if candidate.is_dir():
            return candidate
    message = "Industry pack directory was not found"
    raise FileNotFoundError(message)


def load_industry_pack(path: Path) -> IndustryPack:
    """Validate one YAML pack. Malformed documents raise ValueError."""
    loaded: object = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict) or any(not isinstance(key, str) for key in loaded):
        message = "industry pack must be a mapping"
        raise ValueError(message)
    try:
        return IndustryPack.model_validate(loaded)
    except ValidationError as exc:
        message = "industry pack failed validation"
        raise ValueError(message) from exc


def load_industry_packs(directory: Path) -> dict[str, IndustryPack]:
    """Load every YAML pack in a directory, keyed by its validated id."""
    packs: dict[str, IndustryPack] = {}
    for path in sorted(directory.glob("*.yaml")):
        pack = load_industry_pack(path)
        if pack.id in packs:
            message = f"duplicate industry pack id {pack.id}"
            raise ValueError(message)
        packs[pack.id] = pack
    return packs
