"""
How a backend failure reaches a GraphQL client.

A backend explains a failure with a FHIR `OperationOutcome`. The connector keeps it whole on the
exception (`UpstreamHTTPException`) and `translate_errors` puts it into
`extensions.operationOutcome`, next to the unchanged `extensions.code`. These tests check that the
outcome survives, that the message is a readable sentence (never a Python repr of a list), and that
errors raised inside the gateway itself look exactly as they did before.
"""

import asyncio

import httpx
import pydantic
import pytest
from fastapi import HTTPException
from graphql import GraphQLError

from app.connectors.outcome import UpstreamHTTPException, operation_outcome_of, upstream_error
from app.gql.errors import readable_message, translate_errors


def _outcome(*issues: dict) -> dict:
    """An OperationOutcome with the given issues."""
    return {"resourceType": "OperationOutcome", "issue": list(issues)}


def _run(error: Exception) -> GraphQLError:
    """Run a resolver that raises `error` through `translate_errors` and return the GraphQLError."""

    @translate_errors
    async def resolver():
        raise error

    with pytest.raises(GraphQLError) as caught:
        asyncio.run(resolver())
    return caught.value


# ── the connector side: keeping the outcome ─────────────────────────────────────────────────────


def test_outcome_of_a_real_operation_outcome_is_kept():
    body = _outcome({"severity": "error", "code": "required", "diagnostics": "x"})
    assert operation_outcome_of(httpx.Response(422, json=body)) == body


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500, text="<html>Bad gateway</html>"),  # not JSON
        httpx.Response(422, json={"detail": "plain"}),  # JSON, not an outcome
        httpx.Response(422, json={"resourceType": "Patient"}),  # another resource
        httpx.Response(422, json=_outcome()),  # an outcome without issues
    ],
)
def test_anything_else_gives_no_outcome(response):
    assert operation_outcome_of(response) is None


def test_upstream_error_keeps_status_detail_and_outcome():
    body = _outcome({"severity": "error", "code": "not-found", "diagnostics": "gone"})
    exc = upstream_error(httpx.Response(404, json=body), "gone")
    assert isinstance(exc, HTTPException)  # still an ordinary HTTPException for everything else
    assert (exc.status_code, exc.detail, exc.operation_outcome) == (404, "gone", body)


# ── the GraphQL side ────────────────────────────────────────────────────────────────────────────


def test_outcome_reaches_the_graphql_error():
    body = _outcome(
        {
            "severity": "error",
            "code": "required",
            "diagnostics": "value cannot be empty",
            "expression": ["Organization.address[0].state"],
        },
        {
            "severity": "error",
            "code": "required",
            "diagnostics": "value cannot be empty",
            "expression": ["Organization.address[0].country"],
        },
    )
    detail = [
        {"field": "Organization.address[0].state", "message": "value cannot be empty"},
        {"field": "Organization.address[0].country", "message": "value cannot be empty"},
    ]
    error = _run(UpstreamHTTPException(422, detail, body))

    assert error.extensions["code"] == 422  # unchanged
    assert error.extensions["operationOutcome"] == body  # the new, whole outcome
    # A sentence, not "[{'field': ...}]".
    assert error.message == (
        "Organization.address[0].state: value cannot be empty; "
        "Organization.address[0].country: value cannot be empty"
    )


def test_single_issue_message_is_its_diagnostics():
    body = _outcome({"severity": "error", "code": "not-found", "diagnostics": "Organization/9 not found."})
    error = _run(UpstreamHTTPException(404, "Organization/9 not found.", body))
    assert error.message == "Organization/9 not found."
    assert error.extensions["operationOutcome"] == body


def test_a_backend_failure_without_an_outcome_has_no_outcome_key():
    error = _run(UpstreamHTTPException(502, "<html>Bad gateway</html>", None))
    assert error.extensions == {"code": 502}


def test_errors_raised_inside_the_gateway_are_unchanged():
    error = _run(HTTPException(status_code=403, detail="Missing permission organization:read"))
    assert error.message == "Missing permission organization:read"
    assert error.extensions == {"code": 403}


def test_validation_errors_are_unchanged():
    class Model(pydantic.BaseModel):
        name: str

    with pytest.raises(pydantic.ValidationError) as caught:
        Model()  # type: ignore[call-arg]
    error = _run(caught.value)
    assert error.message == "Validation error"
    assert error.extensions["code"] == 422 and error.extensions["errors"]


@pytest.mark.parametrize(
    ("detail", "expected"),
    [
        ("plain", "plain"),
        ([{"field": None, "message": "just text"}], "just text"),
        ([{"field": "a", "message": "b"}, {"field": "c", "message": "d"}], "a: b; c: d"),
        ([], "[]"),  # nothing readable: falls back to str(), never raises
    ],
)
def test_readable_message(detail, expected):
    assert readable_message(detail) == expected
