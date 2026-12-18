"""
The shape of one entry in `app.schemas.fhir.resource_catalog`: the few facts that differ between the
FHIR resources this gateway exposes. Everything else (types, queries, mutations, translators) is
shared code driven by these entries.

Hand-written, unlike the catalog itself, which `scripts/sync_schemas.py` generates from
fhir-server's routers and search registries.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class SearchParamSpec:
    """One FHIR R4 search parameter of a resource, as fhir-server declares it."""

    # The FHIR parameter name, e.g. `address-city`.
    name: str
    # The FHIR parameter type: string | token | reference | date | number | quantity | uri |
    # special | composite. It decides which value-syntax help is shown to the caller.
    type: str
    # What the parameter searches.
    description: str
    # An example value in FHIR search syntax, or "" when the server declares none.
    example: str = ""
    # For a reference parameter, the resource types it may point at. Empty for other types, and
    # for a Reference(Any) parameter (see `any_target`).
    targets: tuple[str, ...] = ()
    # True for a reference parameter that may point at any resource type.
    any_target: bool = False


@dataclass(frozen=True)
class ResourceSpec:
    """One FHIR resource the gateway exposes."""

    # snake_case key: the `<key>:<action>` permission and the `routes.enabled` entry.
    key: str
    # The FHIR resourceType, which also names the generated model and the GraphQL types.
    resource_type: str
    # fhir-server's collection path, e.g. `/healthcare-services` (other FHIR backends use
    # `/<resource_type>`).
    path: str
    # Every search parameter except the common `_id` / `_lastUpdated`.
    params: tuple[SearchParamSpec, ...] = ()
    # The `_include` values fhir-server supports, e.g. `Location:organization`.
    includes: tuple[str, ...] = ()
    # The `_revinclude` values fhir-server supports.
    revincludes: tuple[str, ...] = ()
