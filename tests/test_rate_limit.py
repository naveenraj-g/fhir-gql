"""The rate limiter counts a GraphQL query as a read and a mutation as a write, and REST calls by their method."""

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.middleware.rate_limit import RateLimitMiddleware

QUERY = "query Find { searchFhirPatients { total } }"
MUTATION = "mutation Make { createFhirPatient(input: {}) { id } }"
TWO_OPERATIONS = "query Find { a } mutation Make { b }"


def build(read_limit: int = 3, write_limit: int = 1) -> TestClient:
    app = FastAPI()
    app.state.redis = None  # the in-process store: no Redis needed
    app.add_middleware(RateLimitMiddleware, read_limit=read_limit, write_limit=write_limit, window_seconds=60)

    @app.post("/gql/fhir")
    async def graphql(request: Request):
        return await request.json()  # echoes the body: it must still arrive intact after the limiter looked at it

    @app.get("/gql/fhir")
    async def graphql_get():
        return {"ok": True}

    @app.api_route("/rest/things", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    async def rest():
        return {"ok": True}

    return TestClient(app)


def status(client: TestClient, payload: object) -> int:
    return client.post("/gql/fhir", json=payload).status_code


def test_queries_use_the_read_budget_and_leave_the_write_budget_alone():
    client = build(read_limit=3, write_limit=1)
    assert [status(client, {"query": QUERY}) for _ in range(3)] == [200, 200, 200]
    assert status(client, {"query": QUERY}) == 429
    # The write budget is untouched by the queries.
    assert status(client, {"query": MUTATION}) == 200
    assert status(client, {"query": MUTATION}) == 429


def test_mutations_do_not_use_the_read_budget():
    client = build(read_limit=2, write_limit=1)
    assert status(client, {"query": MUTATION}) == 200
    assert status(client, {"query": MUTATION}) == 429
    assert status(client, {"query": QUERY}) == 200
    assert status(client, {"query": QUERY}) == 200


def test_the_body_reaches_the_handler_unchanged():
    client = build()
    payload = {"query": QUERY, "variables": {"id": "1"}}
    assert client.post("/gql/fhir", json=payload).json() == payload


def test_operation_name_picks_the_operation_in_a_document_with_several():
    client = build(read_limit=5, write_limit=1)
    assert status(client, {"query": TWO_OPERATIONS, "operationName": "Find"}) == 200  # a read
    assert status(client, {"query": TWO_OPERATIONS, "operationName": "Find"}) == 200  # still reading, write budget unused
    assert status(client, {"query": TWO_OPERATIONS, "operationName": "Make"}) == 200  # the one write
    assert status(client, {"query": TWO_OPERATIONS, "operationName": "Make"}) == 429


@pytest.mark.parametrize(
    "payload",
    [
        {"query": "this is not graphql {"},  # does not parse
        {"query": TWO_OPERATIONS},  # several operations, none chosen
        {"query": TWO_OPERATIONS, "operationName": "Missing"},  # unknown name
        {"query": QUERY, "operationName": "Other"},  # name that is not in the document
        {"nothing": "here"},  # not a GraphQL request
        [],  # empty batch
    ],
)
def test_anything_unclear_counts_as_a_write(payload):
    client = build(read_limit=5, write_limit=1)
    assert status(client, payload) == 200
    assert status(client, payload) == 429


def test_a_batch_is_a_read_only_when_every_operation_reads():
    client = build(read_limit=5, write_limit=1)
    assert status(client, [{"query": QUERY}, {"query": QUERY}]) == 200
    assert status(client, [{"query": QUERY}, {"query": QUERY}]) == 200  # reads: write budget untouched
    assert status(client, [{"query": QUERY}, {"query": MUTATION}]) == 200  # one write
    assert status(client, [{"query": QUERY}, {"query": MUTATION}]) == 429


def test_a_body_that_is_not_json_is_an_ordinary_post_and_counts_as_a_write():
    client = build(read_limit=5, write_limit=1)
    text = {"content": b"query { a }", "headers": {"content-type": "text/plain"}}
    assert client.post("/rest/things", **text).status_code == 200
    assert client.post("/rest/things", **text).status_code == 429


def test_rest_calls_are_judged_by_their_method():
    client = build(read_limit=2, write_limit=2)
    assert [client.get("/rest/things").status_code for _ in range(3)] == [200, 200, 429]
    for method in ("POST", "PUT"):
        assert client.request(method, "/rest/things").status_code == 200
    # Writes of every kind share one budget (PATCH, DELETE too).
    assert client.request("PATCH", "/rest/things").status_code == 429
    assert client.request("DELETE", "/rest/things").status_code == 429


def test_a_graphql_get_is_a_read():
    client = build(read_limit=2, write_limit=1)
    assert [client.get("/gql/fhir").status_code for _ in range(3)] == [200, 200, 429]
    assert status(client, {"query": MUTATION}) == 200
