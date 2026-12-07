"""Offline product-intelligence route."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Request

from app.domain.contracts import IndustryPack, ProductInput, TargetingResult
from app.domain.errors import TargetingError
from app.domain.targeting import generate_targeting

logger = logging.getLogger("buyerscout.targeting")
router = APIRouter()


def error_body(
    code: str,
    message: str,
    *,
    retryable: bool,
    run_id: str | None = None,
) -> dict[str, object]:
    """Return the documented API error document."""
    return {
        "error": {
            "code": code,
            "message": message,
            "run_id": run_id,
            "retryable": retryable,
        }
    }


@router.post("/api/v1/product-intelligence", response_model=TargetingResult)
async def create_product_intelligence(body: ProductInput, request: Request) -> TargetingResult:
    """Build a product profile, ICP, and search plan with the offline provider."""
    packs: dict[str, IndustryPack] = request.app.state.industry_packs
    pack = packs.get(body.industry_id)
    if pack is None:
        raise TargetingError(
            "industry_not_found",
            "industry pack was not found",
            status_code=404,
        )
    result = await generate_targeting(body, pack, request.app.state.llm)
    logger.info("product intelligence completed", extra={"industry_id": pack.id})
    return result
