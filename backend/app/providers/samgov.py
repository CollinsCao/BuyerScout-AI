"""SAM.gov Get Opportunities adapter.

Read from https://open.gsa.gov/api/get-opportunities-public-api/ on 2026-12-08.
The call is GET https://api.sam.gov/opportunities/v2/search. postedFrom and
postedTo are required MM/dd/yyyy dates, and the range cannot exceed one year.
The API key is a query parameter and is never copied into a stored URL, log
line, or error message. A notice without an http(s) uiLink is dropped. Award
notices and archived notices are not marked currently open. 404 means no rows.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlsplit

import httpx

from app.providers.contracts import (
    ProcurementNotice,
    ProcurementRequest,
    ProcurementResponse,
    ProviderUsage,
)
from app.providers.errors import ProviderError
from app.providers.live_http import (
    open_client,
    read_json,
    request_timeout,
    status_error,
    transport_error,
)

_ENDPOINT = "https://api.sam.gov/opportunities/v2/search"
_CLOSED_TYPES = {"award notice", "justification"}


class SamGovProcurementProvider:
    """ProcurementProvider for one page of federal notices."""

    def __init__(
        self,
        api_key: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        today: Callable[[], date] | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._api_key = api_key
        self._transport = transport
        self._today = today or (lambda: datetime.now(UTC).date())
        self._now = now or (lambda: datetime.now(UTC))

    async def search_opportunities(self, request: ProcurementRequest) -> ProcurementResponse:
        """Search one date window. The result page is not walked past `limit`."""
        posted_from, posted_to = _window(request, self._today())
        params = {
            "api_key": self._api_key,
            "postedFrom": posted_from.strftime("%m/%d/%Y"),
            "postedTo": posted_to.strftime("%m/%d/%Y"),
            "title": request.query[:150],
            "limit": str(request.limit),
            "offset": "0",
        }
        try:
            timeout = request_timeout(request.timeout_seconds)
            async with open_client(timeout, self._transport) as client:
                response = await client.get(_ENDPOINT, params=params)
        except httpx.HTTPError as exc:
            raise transport_error(exc) from exc
        if response.status_code == 404:
            return _empty(request)
        if response.status_code != 200:
            raise status_error(response.status_code, response.headers)
        return _response(read_json(response), request, self._now(), self._today())


class DisabledProcurementProvider:
    """Optional procurement path that is off. It does not return fixture notices."""

    async def search_opportunities(self, request: ProcurementRequest) -> ProcurementResponse:
        """Fail closed. The workflow should not call this provider."""
        del request
        message = "SAM.gov procurement is not enabled for this process"
        raise ProviderError(message, code="provider_upstream", retryable=False)


def _window(request: ProcurementRequest, today: date) -> tuple[date, date]:
    if request.posted_from is None and request.posted_to is None:
        return today - timedelta(days=30), today
    if request.posted_from is None or request.posted_to is None:
        message = "posted_from and posted_to must be set together"
        raise ProviderError(message, code="validation_error")
    if (request.posted_to - request.posted_from).days > 366:
        message = "posted date range must be one year or less"
        raise ProviderError(message, code="validation_error")
    return request.posted_from, request.posted_to


def _response(
    payload: object,
    request: ProcurementRequest,
    moment: datetime,
    today: date,
) -> ProcurementResponse:
    if not isinstance(payload, dict):
        message = "malformed provider result"
        raise ProviderError(message, code="provider_upstream", retryable=False)
    rows = payload.get("opportunitiesData")
    if rows is None:
        rows = []
    if not isinstance(rows, list):
        message = "malformed provider result"
        raise ProviderError(message, code="provider_upstream", retryable=False)
    notices: list[ProcurementNotice] = []
    for item in rows:
        notice = _notice(item, moment, today)
        if notice is not None:
            notices.append(notice)
        if len(notices) >= request.limit:
            break
    return ProcurementResponse(
        provider="sam_gov",
        provider_mode="live",
        query=request.query,
        notices=notices,
        usage=_usage(),
    )


def _notice(item: object, moment: datetime, today: date) -> ProcurementNotice | None:
    if not isinstance(item, dict):
        return None
    notice_id = item.get("noticeId")
    title = item.get("title")
    link = _public_url(item.get("uiLink"))
    if not isinstance(notice_id, str) or notice_id.strip() == "":
        return None
    if not isinstance(title, str) or title.strip() == "":
        return None
    if link is None:
        return None
    posted = _posted(item.get("postedDate"))
    active = item.get("active")
    notice_type = item.get("type")
    archive = item.get("archiveDate")
    deadline = item.get("responseDeadLine")
    open_now = _currently_open(active, notice_type, archive, deadline, today)
    awardee = _awardee(item.get("award"))
    excerpt = title.strip()
    if awardee:
        excerpt = f"{excerpt} Awardee: {awardee}."
    metadata = {
        "active": active.strip() if isinstance(active, str) else "",
        "type": notice_type.strip() if isinstance(notice_type, str) else "",
        "archive_date": archive if isinstance(archive, str) else "",
        "response_deadline": deadline if isinstance(deadline, str) else "",
        "currently_open": "true" if open_now else "false",
        "posted_date": posted.isoformat() if posted is not None else "",
    }
    if awardee:
        metadata["awardee"] = awardee[:300]
    try:
        return ProcurementNotice(
            notice_id=notice_id.strip()[:120],
            title=title.strip()[:300],
            url=link,
            posted_at=posted,
            excerpt=excerpt[:1000],
            provider="sam_gov",
            provider_mode="live",
            retrieved_at=moment,
            source_metadata=metadata,
        )
    except ValueError:
        return None


def _currently_open(
    active: object,
    notice_type: object,
    archive: object,
    deadline: object,
    today: date,
) -> bool:
    if not isinstance(active, str) or active.strip().casefold() != "yes":
        return False
    if isinstance(notice_type, str) and notice_type.strip().casefold() in _CLOSED_TYPES:
        return False
    if not isinstance(notice_type, str) or notice_type.strip() == "":
        return False
    if isinstance(archive, str) and archive.strip() not in {"", "null"}:
        return False
    if isinstance(deadline, str) and deadline.strip() not in {"", "null"}:
        parsed = _posted(deadline)
        if parsed is None or parsed < today:
            return False
    return True


def _posted(value: object) -> date | None:
    if not isinstance(value, str) or value.strip() in {"", "null"}:
        return None
    text = value.strip()[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _awardee(value: object) -> str:
    if not isinstance(value, dict):
        return ""
    awardee = value.get("awardee")
    if not isinstance(awardee, dict):
        return ""
    name = awardee.get("name")
    if not isinstance(name, str):
        return ""
    return " ".join(name.split())


def _public_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text == "" or text.casefold() == "null" or "api_key=" in text.casefold():
        return None
    parts = urlsplit(text)
    if parts.scheme not in {"http", "https"} or parts.hostname is None:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    return text[:2048]


def _empty(request: ProcurementRequest) -> ProcurementResponse:
    return ProcurementResponse(
        provider="sam_gov",
        provider_mode="live",
        query=request.query,
        notices=[],
        usage=_usage(),
    )


def _usage() -> ProviderUsage:
    return ProviderUsage(
        operation="procurement",
        provider="sam_gov",
        attempted=1,
        succeeded=1,
        failed=0,
    )
