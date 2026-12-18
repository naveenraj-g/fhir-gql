"""
FHIR R4 CapabilityStatement for the gateway (https://www.hl7.org/fhir/R4/capabilitystatement.html),
served at `GET /gql/fhir/metadata` and built at request time from the same two inputs that build the
GraphQL schema: `routes.enabled` and the generated `CATALOG`. It therefore cannot drift from what
the schema offers: a resource enabled in the config appears here with the operations and search
parameters its GraphQL fields accept, and a disabled one does not.

The gateway speaks GraphQL, not FHIR REST, so the statement describes what a client can do through
the GraphQL fields (`getFhir<Type>`, `searchFhir<Type>`, `createFhir<Type>`, `updateFhir<Type>`,
`deleteFhir<Type>`) in FHIR terms: the interaction codes name the operation each field performs.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.core.config import settings
from app.gql.fhir.resource.extras import EXTRAS
from app.schemas.fhir.resource_catalog import CATALOG
from app.schemas.fhir.resource_spec import ResourceSpec, SearchParamSpec

# Config entries that are not resources: they add GraphQL fields of their own (see schema.py).
_NON_RESOURCE_ROUTES = {"terminology", "fhir_profile", "fhir_validate"}

# The two search parameters every resource has; the catalog leaves them out.
_COMMON_PARAMS = (
    ("_id", "token", "The logical id of the resource."),
    ("_lastUpdated", "date", "When the resource was last changed."),
)

_FULL_INTERACTIONS = ("read", "create", "update", "delete", "search-type")
# An append-only resource (AuditEvent) has no update or delete field.
_APPEND_ONLY_INTERACTIONS = ("read", "create", "search-type")


def _param(resource_type: str, spec: SearchParamSpec) -> dict:
    """One `searchParam` entry, with the targets of a reference parameter in its documentation."""
    doc = spec.description
    if spec.targets:
        doc += " Targets: " + ", ".join(spec.targets) + "."
    elif spec.any_target:
        doc += " Targets: any resource type."
    return {
        "name": spec.name,
        "definition": f"http://hl7.org/fhir/SearchParameter/{resource_type}-{spec.name}",
        "type": spec.type,
        "documentation": doc,
    }


def _resource_entry(spec: ResourceSpec) -> dict:
    """The `rest.resource` entry of one catalog resource."""
    append_only = EXTRAS.get(spec.key) is not None and EXTRAS[spec.key].append_only
    params = [
        {
            "name": name,
            "definition": f"http://hl7.org/fhir/SearchParameter/Resource-{name.lstrip('_')}",
            "type": ptype,
            "documentation": doc,
        }
        for name, ptype, doc in _COMMON_PARAMS
    ]
    params.extend(_param(spec.resource_type, p) for p in spec.params)
    entry = {
        "type": spec.resource_type,
        "profile": f"http://hl7.org/fhir/StructureDefinition/{spec.resource_type}",
        "interaction": [
            {"code": code}
            for code in (
                _APPEND_ONLY_INTERACTIONS if append_only else _FULL_INTERACTIONS
            )
        ],
        "versioning": "no-version",
        "conditionalCreate": False,
        "conditionalUpdate": False,
        "conditionalDelete": "not-supported",
        "searchParam": params,
    }
    if spec.includes:
        entry["searchInclude"] = list(spec.includes)
    if spec.revincludes:
        entry["searchRevInclude"] = list(spec.revincludes)
    return entry


def build_capability_statement(base_url: str) -> dict:
    """The gateway's CapabilityStatement, listing every enabled resource in type order."""
    enabled = [
        name
        for name in dict.fromkeys(settings.routes.enabled)
        if name not in _NON_RESOURCE_ROUTES
    ]
    resources = sorted(
        (_resource_entry(CATALOG[name]) for name in enabled if name in CATALOG),
        key=lambda r: r["type"],
    )

    documentation = (
        "GraphQL gateway in front of FHIR backends: every operation is a GraphQL field at "
        f"{base_url}/gql/fhir. Interaction codes name what each field does (read = "
        "getFhir<Type>, search-type = searchFhir<Type>, create / update / delete = "
        "createFhir / updateFhir / deleteFhir<Type>). A resource without update and delete "
        "is append-only."
    )
    if "terminology" in settings.routes.enabled:
        documentation += (
            " Read-only terminology queries are also served: searchTerminologyConcepts, "
            "terminologyConceptsForField, lookupTerminologyConcept(s), validateTerminologyCode, "
            "translateTerminologyConcept, terminologyCodeSystems, terminologyValueSets and "
            "expandTerminologyValueSet."
        )

    return {
        "resourceType": "CapabilityStatement",
        "status": "active",
        "date": datetime.now(UTC).strftime("%Y-%m-%d"),
        "publisher": settings.app.title,
        "kind": "instance",
        "software": {"name": settings.app.title, "version": settings.app.version},
        "implementation": {"description": settings.app.title, "url": base_url},
        "fhirVersion": "4.0.1",
        "format": ["application/fhir+json"],
        "rest": [
            {
                "mode": "server",
                "documentation": documentation,
                "resource": resources,
            }
        ],
    }
