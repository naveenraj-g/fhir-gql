"""
Carries a FHIR `OperationOutcome` from a connector to the GraphQL layer without flattening it.

A backend (fhir-server, Medplum, OpenEMR, Epic, Oracle Health) explains a failure with an
`OperationOutcome`: a list of issues, each with a severity, a type (`code`: required, duplicate,
not-found, ...), human text (`details` / `diagnostics`) and the element it is about (`expression`).

Each connector's `_extract_detail()` boils that down to a plain string or a list of
`{"field", "message"}` for the older REST-shaped `detail`. That is lossy: the issue type and the
severity are gone. So the connector also raises `UpstreamHTTPException`, which is an ordinary
`HTTPException` (same status code, same `detail`, so nothing that already catches it changes) that
additionally keeps the original outcome. `app.gql.errors.translate_errors` puts it into the GraphQL
error's `extensions.operationOutcome`, where a client can read it as standard FHIR.
"""

import httpx
from fastapi import HTTPException


class UpstreamHTTPException(HTTPException):
    """
    An `HTTPException` for a failed backend call that also keeps the backend's `OperationOutcome`.

    Args:
        status_code:       The backend's HTTP status code, forwarded as is.
        detail:            The flattened, REST-shaped detail (string or list of dicts), unchanged
                           from what connectors have always raised.
        operation_outcome: The backend's full `OperationOutcome` resource, or None when the
                           backend's answer was not one (an HTML error page, plain text, ...).
    """

    def __init__(
        self,
        status_code: int,
        detail: str | list[dict] | None,
        operation_outcome: dict | None = None,
    ) -> None:
        super().__init__(status_code=status_code, detail=detail)
        # None for anything that is not a FHIR OperationOutcome, so callers can test it directly.
        self.operation_outcome = operation_outcome


def operation_outcome_of(response: httpx.Response) -> dict | None:
    """
    The `OperationOutcome` in a backend's error response, or None.

    Returns the parsed body only when it really is an OperationOutcome with at least one issue; any
    other body (not JSON, another resource type, an empty outcome) gives None, so the caller falls
    back to the flattened `detail` alone.
    """
    try:
        body = response.json()
    except Exception:
        # Not JSON at all: nothing to preserve.
        return None
    if (
        isinstance(body, dict)
        and body.get("resourceType") == "OperationOutcome"
        and body.get("issue")
    ):
        return body
    return None


def upstream_error(response: httpx.Response, detail: str | list[dict]) -> UpstreamHTTPException:
    """
    Build the exception a connector raises for a non-2xx backend response.

    Args:
        response: The failed httpx response.
        detail:   The connector's own flattened detail (its `_extract_detail(response)`).

    Returns:
        An `UpstreamHTTPException` with the response's status code, the given detail, and the
        backend's OperationOutcome when it sent one. Use as `raise upstream_error(r, detail)`.
    """
    return UpstreamHTTPException(
        status_code=response.status_code,
        detail=detail,
        operation_outcome=operation_outcome_of(response),
    )
