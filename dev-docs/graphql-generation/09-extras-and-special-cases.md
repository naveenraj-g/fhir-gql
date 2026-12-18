# 09 – Extras and special cases

File: `app/gql/resource/extras.py`

The builder is **generic**: it must never say "if this is a Patient...". But a few resources really
are different. The rule of the project is:

> Behaviour only one resource has goes in `extras.py`. Do not put resource names in the builder.

## How it works

`extras.py` has a small dataclass of **switches and additions**:

```python
@dataclass(frozen=True)
class ResourceExtras:
    typed_includes: tuple[str, ...] = ()   # extra resource types to give typed include lists
    fields: tuple[ExtraField, ...] = ()    # extra fields on the search result
    list_query: bool = False               # also offer the older getFhir<Plural>(limit:) query
    append_only: bool = False              # no update / delete mutations
    user_link: bool = False                # the "link a user" operations
    link_on_create: bool = False           # createFhirPatient(linkMe: true)
```

and a dictionary that says which resource gets which:

```python
EXTRAS = {
    "organization": ResourceExtras(list_query=True),
    "location":     ResourceExtras(typed_includes=("Organization",), fields=(distances...), list_query=True),
    "audit_event":  ResourceExtras(append_only=True),
    "patient":      ResourceExtras(user_link=True, link_on_create=True),
    "practitioner": ResourceExtras(user_link=True),
}
```

A resource not in the dictionary gets `ResourceExtras()` (all off). The builder just asks
`EXTRAS.get(spec.key, ResourceExtras())` and reacts to the switches — it never learns names.

## Each special case

### `list_query` – the older list-only query (Organization, Location)

Adds `getFhirOrganizations(limit:, ...)` that returns just a list of matches. It exists for early
callers who used it before `searchFhir...` existed. The same search underneath; it simply returns
`result.matches`.

### `typed_includes` – typed included resources (Location)

A Location search can `_include` its Organization. Normally included resources come back only as
raw JSON in `included`. With `typed_includes=("Organization",)` the search result also gets a
fully typed `includedOrganizations` list.

### `fields` – extra result fields (Location `distances`)

When you search Locations with `near`, fhir-server attaches a *distance extension* to each match.
`ExtraField` describes one extra column of the search result: its name, GraphQL type, description
and a function that computes it from the parsed search. For Location:

```python
ExtraField(name="distances", annotation=list[FhirLocationDistanceType],
           description="For a `near` search, how far each match is from the searched point.",
           value=location_distances)
```

`_result_type` just adds it to its `columns` table ([04](04-building-one-resource.md)).

### `append_only` – AuditEvent

An audit log must not be edited or deleted. fhir-server answers 405 to PATCH/DELETE for it, so the
builder **removes** the `updateFhirAuditEvent` and `deleteFhirAuditEvent` fields from the schema.

### `user_link` / `link_on_create` – Patient and Practitioner

fhir-server can connect a login account (an IAM user, identified by the JWT `sub`) to a Patient or
Practitioner record, so that "my records" works. This adds:

| Field | Kind | Purpose |
|-------|------|---------|
| `searchMyFhirPatients(...)` | query | the same search, only the caller's own linked records (`GET /patients/me`) |
| `getFhirPatientUserLink(id)` | query | which user is linked to this record |
| `linkFhirPatientUser(id, userId)` | mutation | link a user (needs `patient:link`) |
| `unlinkFhirPatientUser(id)` | mutation | clear the link |
| `createFhirPatient(input, linkMe: true)` | mutation arg | create and link the caller in one go (self sign-up) |

This is a **fhir-server-only** feature, so each of these calls `_require_internal(spec)` and answers
501 if the active connector isn't `internal`. (Medplum links users in a different way, and the
gateway never tested these calls against it.) `FhirUserLinkType` is the small answer type
(`resourceId`, `userId`).

`link` is its own permission (`patient:link`), separate from `create`/`update`, because deciding
*who a person is* is a security-sensitive act, normally done by a verification flow or an admin.

## The `/metadata` CapabilityStatement (a second thing built from the same ingredients)

`app/gql/capability.py` serves `GET /metadata`, a standard FHIR **CapabilityStatement** ("here is
what this server can do"). It is built at request time from the **same two inputs** as the schema:
`routes.enabled` and the `CATALOG`. So it cannot disagree with the GraphQL schema: an enabled
resource is listed with its search parameters, a disabled one is not, and an append-only resource
(AuditEvent) is listed without `update` / `delete`. `tests/test_capability.py` checks that the
statement matches the schema.

## `permission_name`

A tiny helper in the same file: the permission checked for a resource normally equals its catalog
key (`patient:read`). The one exception: key `list_resource` uses the name `list`
(`list:read`), because fhir-server's Python package can't be called `list` (it would shadow the
built-in), but its public permission name is `list`. The gateway must check the same name or a token
granted `list:read` would be refused.

## The terminology queries (not a resource)

`app/gql/terminology.py` is the one **hand-written** part of the schema. Terminology (code systems,
value sets, concept lookup/validation/translation) is not a FHIR resource and has no create/update/
delete, so it has no catalog entry. It's a `TerminologyQuery` class with typed output classes
(`TerminologyConcept`, `TerminologyCodeSystem`, `TerminologyValueSet`, ...) and read-only queries
that forward the caller's token to fhir-server. It's mixed into `Query` only when `terminology` is in
`routes.enabled` ([06](06-composing-the-schema.md)).

## Rule of thumb for adding a special case

1. Is it just *data* about a resource (a path, a filter)? → it belongs in fhir-server and arrives
   through the catalog. Do **not** add it here.
2. Is it *behaviour* that only one or two resources have? → add a switch/field to `ResourceExtras`,
   teach the builder to react to the **switch** (not the name), and set it in `EXTRAS`.
3. Is it a new **non-plain-CRUD fhir-server route**? Same treatment as the user-link: it needs a
   switch, a builder branch, a translator path method, and a note that it's `internal`-only if other
   backends don't have it.

Next: [10 – How to change things](10-how-to-change-things.md)
