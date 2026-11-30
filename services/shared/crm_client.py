"""Send a validated Agent payload to the single Revy CRM endpoint."""

from http.client import HTTPSConnection, HTTPException
from typing import Literal, TypedDict
from urllib.parse import urlsplit

from pydantic import ValidationError

from schemas.crm_request import CRMRequest, CRMResponse

import logging

logger = logging.getLogger(__name__)

class CRMResult(TypedDict, total=False):
    outcome: Literal["accepted", "scheduled", "rejected", "unknown", "configuration_error"]
    http_status: int
    status: str
    id: int


def send_crm_request(
    request: CRMRequest,
    *,
    endpoint: str,
    token: str,
    timeout: float = 10.0,
) -> CRMResult:
    """Send one POST and return its outcome without retrying ambiguous results."""
    try:
        url = urlsplit(endpoint)
        port = url.port
    except ValueError:
        return {"outcome": "configuration_error"}

    if (
        url.scheme != "https" or not url.hostname or not url.path
        or url.fragment or url.username is not None or not token.strip()
    ):
        return {"outcome": "configuration_error"}

    target = url.path
    if url.query:
        target += "?" + url.query
    logger.info(
    "[CRM OUTGOING PAYLOAD]\n%s",
    request.model_dump_json(
        exclude_none=True,
        indent=2,
    ),
    )
    connection = HTTPSConnection(url.hostname, port, timeout=timeout)
    try:
        connection.request(
            "POST",
            target,
            body=request.model_dump_json(exclude_none=True).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        response = connection.getresponse()
        http_status = response.status
        if 400 <= http_status < 500 and http_status != 408:
            return {"outcome": "rejected", "http_status": http_status}
        if http_status not in (200, 201):
            return {"outcome": "unknown", "http_status": http_status}
        body = response.read()
    except (OSError, HTTPException, ValueError):
        return {"outcome": "unknown"}
    finally:
        connection.close()

    try:
        parsed = CRMResponse.model_validate_json(body)
    except ValidationError:
        return {"outcome": "unknown", "http_status": http_status}

    result: CRMResult = {
        "outcome": "accepted" if request.type_booking is None else "unknown",
        "http_status": http_status,
    }
    if parsed.status is not None:
        result["status"] = parsed.status
    if request.type_booking is not None and parsed.status == "scheduled" and parsed.id is not None:
        result["outcome"] = "scheduled"
        result["id"] = parsed.id
    return result
