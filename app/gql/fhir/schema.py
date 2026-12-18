"""
Composes the GraphQL schema from each resource's Query/Mutation fields and exposes it as a
FastAPI-mountable router.

Every resource in app.schemas.fhir.resource_catalog can be exposed; app.gql.fhir.resource builds its fields
and `configs/config.yaml`'s `routes.enabled` (mirrors fhir-server) decides which ones are in the
schema. A resource added to fhir-server arrives with `scripts/sync_schemas.py` and one new line in
`routes.enabled`.

GraphQL is this service's only transport - there is no REST layer.
"""

import strawberry
from strawberry.fastapi import GraphQLRouter

from app.core.config import settings
from app.gql.context import get_context
from app.gql.fhir.resource import build_resource
from app.gql.fhir.terminology import TerminologyQuery
from app.gql.logging import GqlLoggingExtension
from app.gql.test_subscription import TestQuery, TestSubscription
from app.schemas.fhir.resource_catalog import CATALOG

# Entries of `routes.enabled` that are not FHIR resources but other parts of the schema, switched
# on by the same list (as fhir-server does): `terminology` adds the read-only terminology queries
# (app.gql.fhir.terminology). fhir-server's `fhir_profile` and `fhir_validate` have no GraphQL
# counterpart; they are accepted and ignored so one list can be shared between the two services.
_NON_RESOURCE_ROUTES = {"terminology", "fhir_profile", "fhir_validate"}


def _enabled_resources() -> list[str]:
    enabled = [
        name
        for name in dict.fromkeys(settings.routes.enabled)
        if name not in _NON_RESOURCE_ROUTES
    ]
    unknown = [name for name in enabled if name not in CATALOG]
    if unknown:
        raise RuntimeError(
            f"routes.enabled contains unknown resource(s) {unknown}; "
            f"valid names: {sorted(CATALOG)}"
        )
    return enabled


def _compose(enabled: list[str]) -> tuple[type, type | None]:
    query_bases: list[type] = []
    mutation_bases: list[type] = []
    for name in enabled:
        query_mixin, mutation_mixin = build_resource(CATALOG[name])
        query_bases.append(query_mixin)
        mutation_bases.append(mutation_mixin)

    # GraphQL requires a Query root with at least one field — TestQuery.hello
    # is always present so an empty routes.enabled still yields a valid schema.
    # The terminology queries are one more mixin, present only when `terminology` is enabled.
    if "terminology" in settings.routes.enabled:
        query_bases.append(TerminologyQuery)

    query = strawberry.type(
        type(
            "Query",
            (*query_bases, TestQuery),
            {"__doc__": "Root GraphQL query type — composed from routes.enabled."},
        )
    )
    mutation = (
        strawberry.type(
            type(
                "Mutation",
                tuple(mutation_bases),
                {
                    "__doc__": "Root GraphQL mutation type — composed from routes.enabled."
                },
            )
        )
        if mutation_bases
        else None
    )
    return query, mutation


Query, Mutation = _compose(_enabled_resources())


@strawberry.type
class Subscription(TestSubscription):
    """"""


schema = strawberry.Schema(
    query=Query,
    mutation=Mutation,
    subscription=Subscription,
    # One log line per operation — see app/gql/logging.py's docstring.
    extensions=[GqlLoggingExtension],
)

# GraphiQL (the in-browser IDE served on GET /gql/fhir) is convenient for
# local/dev testing but disabled in production to avoid exposing schema
# introspection and a live query console publicly.
#
# allow_queries_via_get=False is required for auth correctness, not just
# style: with it left at Strawberry's default (True), a client could send a
# full GraphQL operation as `GET /gql/fhir?query=...`. Auth is enforced inside
# get_context() (see app/gql/context.py) rather than as a router-level
# FastAPI dependency, specifically so the bare GraphiQL HTML/JS shell can
# still load without an Authorization header — a browser navigating to
# GET /gql/fhir cannot attach one. If GET could also execute operations,
# that path would bypass auth entirely.
fhir_graphql_router = GraphQLRouter(
    schema,
    context_getter=get_context,
    graphql_ide="graphiql" if settings.ENVIRONMENT != "production" else None,
    allow_queries_via_get=False,
)
