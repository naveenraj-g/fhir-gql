"""
The few things a particular resource's search result has beyond the shared shape.

Everything a resource gets is generated from its catalog entry (app.gql.fhir.resource.builder); this
module is the one place for an exception, so the builder itself stays free of resource names.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import strawberry

# The FHIR extension a Location `near` match carries its distance in.
_DISTANCE_URL = "http://hl7.org/fhir/StructureDefinition/location-distance"


@strawberry.type(
    description="How far one match of a `near` search is from the searched point."
)
class FhirLocationDistanceType:
    """The `location-distance` extension of one `Bundle.entry.search`."""

    location_id: str = strawberry.field(description="The matching Location's id.")
    value: float = strawberry.field(description="The distance.")
    unit: str = strawberry.field(description="The distance's unit, e.g. km.")


def location_distances(result: Any) -> list[FhirLocationDistanceType]:
    """Each match's location-distance extension (present on `near` searches)."""
    distances = []
    for resource, extensions in zip(result.matches, result.match_extensions):
        for ext in extensions:
            if ext.get("url") == _DISTANCE_URL and ext.get("valueDistance"):
                distance = ext["valueDistance"]
                distances.append(
                    FhirLocationDistanceType(
                        location_id=resource["id"],
                        value=distance["value"],
                        unit=distance.get("unit", ""),
                    )
                )
    return distances


@strawberry.type(
    description=(
        "Which IAM end-user is linked to a Patient or Practitioner record. fhir-server keeps "
        "this link on the record itself (it is not a FHIR element and never appears in the "
        "resource); the linked user's own `searchMy...` query returns that record."
    )
)
class FhirUserLinkType:
    """The `{<resource>_id, user_id}` object fhir-server answers `/{id}/user` with."""

    resource_id: str = strawberry.field(
        description="The Patient or Practitioner id the link belongs to."
    )
    user_id: str | None = strawberry.field(
        description="The linked IAM user id (a JWT `sub`), or null when the record is not linked."
    )


@dataclass(frozen=True)
class ExtraField:
    """One additional field of a search result."""

    # Python attribute name (Strawberry camel-cases it).
    name: str
    # The field's GraphQL annotation.
    annotation: Any
    # What it holds, for the schema.
    description: str
    # parsed searchset -> the field's value.
    value: Callable[[Any], Any]


@dataclass(frozen=True)
class ResourceExtras:
    """What one resource adds to the shared behaviour."""

    # Other resource types whose included resources get their own typed list
    # (`included<Plural>`), besides the resource's own type.
    typed_includes: tuple[str, ...] = ()
    # Additional search result fields.
    fields: tuple[ExtraField, ...] = ()
    # Keep the older list-only query `getFhir<Plural>(limit: ...)` for existing callers.
    list_query: bool = False
    # An append-only resource (AuditEvent): fhir-server has no PATCH and no DELETE for it, so the
    # gateway offers create / get / search only and leaves out the update and delete mutations.
    append_only: bool = False
    # Patient and Practitioner can be linked to the IAM user who acts as that record (fhir-server's
    # `PUT|GET|DELETE /{id}/user` and the `/me` search). Adds `searchMyFhir<Plural>`,
    # `getFhir<Type>UserLink`, `linkFhir<Type>User` and `unlinkFhir<Type>User`. This is a
    # fhir-server feature, so it is only served on the `internal` connector.
    user_link: bool = False
    # Patient only: `createFhirPatient(linkMe: true)` links the new record to the caller on create
    # (fhir-server's `?link_me=true`, a self-signup).
    link_on_create: bool = False


# resource key -> its additions. A resource not listed here has none.
EXTRAS: dict[str, ResourceExtras] = {
    "organization": ResourceExtras(list_query=True),
    "location": ResourceExtras(
        typed_includes=("Organization",),
        fields=(
            ExtraField(
                name="distances",
                annotation=list[FhirLocationDistanceType],
                description="For a `near` search, how far each match is from the searched point.",
                value=location_distances,
            ),
        ),
        list_query=True,
    ),
    # R4 says servers do not generally accept update or delete on audit records, and
    # fhir-server answers 405 to both.
    "audit_event": ResourceExtras(append_only=True),
    # The two resources a user can be linked to; see ResourceExtras.user_link.
    "patient": ResourceExtras(user_link=True, link_on_create=True),
    "practitioner": ResourceExtras(user_link=True),
}


# Resources whose permission name on fhir-server differs from their catalog key. `List`'s Python
# modules are `list_resource` (a package called `list` would shadow the built-in), but its public
# permissions are `list:<action>`; the gateway must check the same name the backend does, or a
# token granted `list:read` would be refused here.
_PERMISSION_NAMES = {"list_resource": "list"}


def permission_name(key: str) -> str:
    """The `<name>:<action>` permission name of the resource with catalog key `key`."""
    return _PERMISSION_NAMES.get(key, key)
