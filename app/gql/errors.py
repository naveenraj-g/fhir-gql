"""
Maps REST-style exceptions raised by the connector layer into GraphQL errors.

A connector's get/post/patch/delete (app.connectors.internal.InternalConnector,
app.connectors.medplum.MedplumConnector) raises a plain FastAPI
`HTTPException` on a non-2xx response from the downstream FHIR backend, or
the app-wide `AppError` base class (see app/core/errors.py). Mutation
resolvers also call `input.to_pydantic()`, which runs Pydantic validation
(`min_length`, custom validators, ...) on the GraphQL input type, and can
raise `pydantic.ValidationError`. None of these exception types mean
anything to a GraphQL client on their own — left unhandled, Strawberry
would report every one of them as a generic "unexpected error" with no
status code. `translate_errors` converts them into `graphql.GraphQLError`
carrying the original status code (in `extensions.code`) and message.

When the failure came from a FHIR backend that explained itself with an
`OperationOutcome`, the connector raises `UpstreamHTTPException`
(app.connectors.outcome) and the whole outcome is passed on in
`extensions.operationOutcome`, so a client can read the issue types, severities
and element paths as standard FHIR instead of a flattened string.
"""

import functools
from collections.abc import Awaitable, Callable

import pydantic
from fastapi import HTTPException
from graphql import GraphQLError

from app.connectors.outcome import UpstreamHTTPException
from app.core.errors import AppError


def readable_message(detail: object) -> str:
    """
    A plain sentence for a GraphQL error message, from an `HTTPException.detail`.

    `detail` is a string for a single failure, or a list of `{"field", "message"}` entries when a
    backend reported several issues or named a field (see the connectors' `_extract_detail`).
    Calling `str()` on that list produced a Python repr such as `[{'field': 'a', 'message': 'b'}]`
    in the message; here the entries are joined into one readable sentence instead
    ("a: b; c: d"). The structured data is not lost: it travels in `extensions.operationOutcome`.
    """
    if isinstance(detail, list):
        parts = []
        for entry in detail:
            if isinstance(entry, dict):
                field, message = entry.get("field"), entry.get("message")
                if message:
                    parts.append(f"{field}: {message}" if field else str(message))
            else:
                parts.append(str(entry))
        if parts:
            return "; ".join(parts)
    return str(detail)


def translate_errors[T](
    resolver: Callable[..., Awaitable[T]],
) -> Callable[..., Awaitable[T]]:
    """
    Decorator for async Strawberry resolver/mutation methods.

    Catches `HTTPException` / `AppError` / `pydantic.ValidationError` raised
    anywhere in the resolver's call chain (RBAC check via
    require_gql_permission, `input.to_pydantic()`, or the service call
    itself) and re-raises as a `GraphQLError`. Any other exception is left
    to propagate unchanged so Strawberry's default handling — and the
    process logs — still surface genuine bugs rather than masking them.
    """

    @functools.wraps(resolver)
    async def wrapper(*args, **kwargs):
        try:
            return await resolver(*args, **kwargs)
        except HTTPException as exc:
            # The status code is always sent, as before. `operationOutcome` is added only when
            # the backend sent one (UpstreamHTTPException), so errors raised inside the gateway
            # (permissions, "not supported", ...) look exactly as they always did.
            extensions: dict = {"code": exc.status_code}
            outcome = (
                exc.operation_outcome
                if isinstance(exc, UpstreamHTTPException)
                else None
            )
            if outcome:
                extensions["operationOutcome"] = outcome
            raise GraphQLError(
                readable_message(exc.detail), extensions=extensions
            ) from exc
        except AppError as exc:
            raise GraphQLError(
                exc.message, extensions={"code": exc.status_code}
            ) from exc
        except pydantic.ValidationError as exc:
            # Same status code and same `.errors()` shape FastAPI's own
            # RequestValidationError handler returns under `detail` in REST
            # (see validation_exception_handler in app/main.py) — carried here
            # under extensions.errors so both transports can share one
            # frontend error-normalizer.
            raise GraphQLError(
                "Validation error", extensions={"code": 422, "errors": exc.errors()}
            ) from exc

    return wrapper
