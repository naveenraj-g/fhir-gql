"""
Is a request a read or a write, for rate limiting?

A plain REST call says so in its HTTP method (GET, HEAD and OPTIONS read; POST, PUT, PATCH and DELETE write). GraphQL does
not: every operation is a POST to one endpoint, so the method cannot tell a query from a mutation, and judging by method
alone made every GraphQL call (a search, a page load) spend the small write budget. For a GraphQL request the kind is the
operation's own type: a query or subscription reads, a mutation writes.

Anything that cannot be judged safely counts as a write (the strict budget): an unparseable document, an unknown
`operationName`, a document with several operations and no name, a body that is too large to look at, a batch that
contains any mutation. A POST whose body is not a GraphQL request (a REST call) is a write by its method.
"""

import json
from functools import lru_cache

from fastapi import Request
from graphql import GraphQLError, OperationDefinitionNode, OperationType, parse

READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

# A GraphQL request is a few kilobytes at most; anything bigger is not worth parsing for a rate-limit decision.
MAX_BODY_BYTES = 256 * 1024
# A batch is a JSON array of requests; more than this many is treated as a write without looking at them.
MAX_BATCH = 50


@lru_cache(maxsize=512)
def _operations(document: str) -> tuple[tuple[str | None, bool], ...] | None:
    """The `(name, is_read)` of each operation in a GraphQL document, or None when it does not parse. Cached: the same few
    documents arrive over and over, and the gateway parses them again itself."""
    try:
        parsed = parse(document, no_location=True)
    except GraphQLError:
        return None
    return tuple(
        (definition.name.value if definition.name else None, definition.operation != OperationType.MUTATION)
        for definition in parsed.definitions
        if isinstance(definition, OperationDefinitionNode)
    )


def _graphql_payload_is_read(payload: object) -> bool | None:
    """True/False for one GraphQL request object (query, subscription or mutation); None when it is not a GraphQL request."""
    if not isinstance(payload, dict) or not isinstance(payload.get("query"), str):
        return None
    operations = _operations(payload["query"])
    if not operations:
        return False  # does not parse, or holds no operation: strict
    name = payload.get("operationName")
    if isinstance(name, str) and name:
        chosen = [is_read for operation_name, is_read in operations if operation_name == name]
        return chosen[0] if len(chosen) == 1 else False
    return operations[0][1] if len(operations) == 1 else False


async def is_read_request(request: Request) -> bool:
    """True when the request only reads (the generous budget), False when it writes or cannot be told."""
    if request.method in READ_METHODS:
        return True
    if request.method != "POST":
        return False

    # Only JSON bodies can be GraphQL; anything else (a form, a file, nothing) is an ordinary POST.
    if "json" not in request.headers.get("content-type", "").lower():
        return False
    try:
        length = int(request.headers.get("content-length", ""))
    except ValueError:
        return False  # no length (chunked): do not read an unbounded body just to count it
    if length > MAX_BODY_BYTES:
        return False

    try:
        payload = json.loads(await request.body())
    except (ValueError, UnicodeDecodeError):
        return False

    if isinstance(payload, list):
        if not payload or len(payload) > MAX_BATCH:
            return False
        kinds = [_graphql_payload_is_read(item) for item in payload]
        return all(kind is True for kind in kinds)
    return _graphql_payload_is_read(payload) is True
