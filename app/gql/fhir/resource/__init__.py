"""
The FHIR resources on the GraphQL gateway.

One implementation serves every resource, whichever connector is active. Nothing here maps fields:
the GraphQL types are derived from the generated Pydantic models (app.schemas.fhir.resources,
shared with fhir-server) by app.gql.fhir.fhir_types, both backends speak FHIR R4 JSON, and a connector
translator only supplies the URL paths, the search wiring and the PATCH body shape.

Layout:
- builder.py      builds a resource's get / search / create / update / delete fields.
- search_args.py  turns the resource's search parameters into typed GraphQL arguments.
- extras.py       the few per-resource additions (Location distances, the older list queries).

What differs between resources is data: app.schemas.fhir.resource_catalog, generated from fhir-server
by scripts/sync_schemas.py.

Request path: resolver -> `require_gql_permission` -> `translator_for(spec)` for the paths and
params -> the container's connector for the HTTP call -> fhir-server or Medplum.
"""

from app.gql.fhir.resource.builder import build_resource, names_for

__all__ = ["build_resource", "names_for"]
