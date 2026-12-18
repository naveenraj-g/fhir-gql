# fhir-gql

A GraphQL gateway that sits in front of a FHIR R4 data server. It owns authentication
(JWT), RBAC, rate limiting and the GraphQL schema; it never touches a database itself.

**Scope:** all 52 FHIR R4 resources fhir-server serves, on the `internal` and `medplum`
connectors. `openemr`, `epic` and `oracle_health` support Organization and Location only; asking
them for another resource returns a "not supported" (501) error.

```
Client (web / mobile / AI agent)
        │  HTTPS — GraphQL (POST /gql/fhir), JWT Bearer
        ▼
   fhir-gql  (this service: auth, RBAC, rate limit, schema)
        │  one active connector, chosen by config
        ├──────────────► internal  = our own fhir-server (`/organizations`, `/patients`, ...)
        ├──────────────► medplum   = a Medplum server (`/Organization`, `/Patient`, ...)
        ├──────────────► openemr   = OpenEMR's FHIR R4 API (`/Organization`, `/Location`)
        └──────────────► epic      = Epic on FHIR sandbox, read-only (`/Organization`, `/Location`)
```

GraphQL is the only transport — there is no REST layer. `GET /health` exists for probes.

## How a request flows

```
GraphQL resolver (built per resource by app/gql/fhir/resource/builder.py)
  → require_gql_permission(info, "<resource>", "<action>")   # JWT claims → RBAC
  → active connector (app/connectors/<name>/client.py)       # the HTTP call
      paths / search params / PATCH body from the active translator
      (app/connectors/translator_registry.py)
  → fhir-server or Medplum
```

- The resource is **genuine FHIR R4 JSON end to end**. The GraphQL types are generated from the
  Pydantic models in `app/schemas/` (generated in fhir-server, copied by `scripts/sync_schemas.py`), and both backends speak the same shape, so there is no
  per-field mapping. A translator only supplies the URL paths, the search wiring and the PATCH body
  (`internal`: a plain partial object; `medplum`: an RFC 6902 JSON Patch array).
- **Search is real FHIR R4 search** on both backends (`app/connectors/fhir_search.py`). Every R4
  search parameter of the resource is a typed GraphQL argument; modifiers (`name:exact`), chains
  (`partof.name`) and anything else go through the generic `params` argument. `count`, `offset`,
  `sort`, `total`, `include` and `revinclude` are their own arguments.

## What is exposed

Every resource has the same five operations (`Observation` shown):

| Operation | Field | Permission |
|---|---|---|
| Read by id | `getFhirObservation` | `observation:read` |
| FHIR search | `searchFhirObservations` | `observation:read` |
| Create | `createFhirObservation` | `observation:create` |
| Merge-patch update | `updateFhirObservation` | `observation:update` |
| Delete | `deleteFhirObservation` | `observation:delete` |

`searchFhir…` returns the whole searchset (matches, included resources, total, paging links,
warnings for ignored parameters). Organization and Location also keep the older matches-only
`getFhirOrganizations` / `getFhirLocations`. Patient and Practitioner's fhir-server-only
operations (`/me`, linking a user) are not exposed.

Which resources are in the schema is set by `routes.enabled` in `configs/config.yaml` (names are
the keys of `app/schemas/fhir/resource_catalog.py`); a restart is required.

**Per-connector capabilities** (which operations and FHIR search parameters each backend supports, and how it behaves
when one is not supported) are in [`docs/connector-capabilities.md`](docs/connector-capabilities.md).

## Directory layout

```
app/
├── auth/          # JWT validation + RBAC
├── connectors/    # base.py (contracts), fhir_search.py (shared FHIR search plumbing),
│                  # registry.py (connector selection), translator_registry.py,
│                  # one folder per backend (client + translators)
├── core/          # settings, logging, redis, request context, security headers
├── di/            # dependency-injector container
├── errors/        # auth errors
├── fhir_client/   # terminology client
├── gql/           # shared by every GraphQL API: context, permissions, errors, logging
│   └── fhir/      # the FHIR API (/gql/fhir): schema.py, fhir_types.py, search types,
│                  # terminology, capability, resource/ (the shared builder)
├── schemas/fhir/  # generated: FHIR R4 models + resource_catalog.py (synced from fhir-server)
└── middleware/    # access log, Redis-backed rate limiting
configs/           # config.yaml (behaviour) and connectors/<name>.yaml (per-connector settings)
docker/connectors/openemr/   # a local OpenEMR for connector experiments
dev-docs/          # planning and research notes (see dev-docs/README.md for what is current)
```

## Setup

Dependencies are managed with [uv](https://docs.astral.sh/uv/).

```bash
uv sync                        # install dependencies into .venv
cp .env.example .env           # IAM issuer/JWKS, Redis, secrets
just dev                       # uvicorn app.main:app --port 8005 --reload
```

- `.env` needs a BetterAuth-compatible IAM issuer for JWT validation (`IAM_JWKS_URL`, `IAM_ISSUER`).
  `REDIS_URL` is used for rate limiting and falls back to an in-process store if Redis is
  unreachable (`redis.enabled: false` skips it).
- Which backend is live: `connectors.active` in `configs/config.yaml` (`internal`, `medplum`, `openemr`, `epic` or `oracle_health`).
  Each connector's own settings are in `configs/connectors/<name>.yaml`; the fhir-server address is
  `connectors.internal.base_url` (override with `CONNECTORS__INTERNAL__BASE_URL`). Medplum needs
  `CONNECTORS__MEDPLUM__CLIENT_ID` and `…__CLIENT_SECRET`. OpenEMR needs
  `CONNECTORS__OPENEMR__CLIENT_ID` and `…__PRIVATE_KEY_PATH` (an RSA private key; the matching public
  JWKS is registered in OpenEMR). It logs in with a signed JWT (RS384), not a secret. OpenEMR limits
  (verified live): with these system scopes it is **read-only** here (writes answer 405). `epic` is read-only too. Location has no write routes,
  Organization has no delete, and Organization create/update need an admin user login that system
  scopes can't provide (401). Scopes are `connectors.openemr.scope`.
- **Login to each backend** is set by `auth_method` in `configs/connectors/<name>.yaml`, handled by one shared
  `app/connectors/token_manager.py`: `token_passthrough` (internal: forwards the caller's JWT), `client_secret`
  (client id + secret) or `private_key_jwt` (signed JWT checked against a registered public JWKS). A backend that
  supports both can switch with one line. Credentials are env vars (`CONNECTORS__<NAME>__CLIENT_ID`, `…__CLIENT_SECRET`,
  `…__PRIVATE_KEY_PATH`), never the YAML.
- Any setting can be overridden by an environment variable using `__` for nesting.

## Terminology

fhir-server's terminology service (`/api/v1/terminology`) is exposed as read-only GraphQL queries
(`app/gql/fhir/terminology.py`): `searchTerminologyConcepts`, `terminologyConceptsForField`,
`lookupTerminologyConcept`, `lookupTerminologyConcepts`, `validateTerminologyCode`,
`translateTerminologyConcept`, `terminologyCodeSystems`, `terminologyValueSets` and
`expandTerminologyValueSet`. It is switched on by listing `terminology` in `routes.enabled`; the
caller's bearer token is forwarded to fhir-server. `fhir_profile` and `fhir_validate` have no
GraphQL counterpart and are ignored if listed.

## Linking a user to a Patient or Practitioner

fhir-server can tie a Patient or Practitioner to the IAM user who acts as that record (the link is
not a FHIR element and never appears in the resource). The gateway mirrors its routes for both
resources (`ResourceExtras.user_link` in `app/gql/fhir/resource/extras.py`):

| GraphQL | fhir-server | Permission |
|---|---|---|
| `searchMyFhirPatients` / `searchMyFhirPractitioners` | `GET /patients/me`, `/practitioners/me` | `<resource>:read` |
| `getFhirPatientUserLink(id)` / `getFhirPractitionerUserLink(id)` | `GET /{id}/user` | `<resource>:read` |
| `linkFhirPatientUser(id, userId)` / `linkFhirPractitionerUser(id, userId)` | `PUT /{id}/user` | `<resource>:link` |
| `unlinkFhirPatientUser(id)` / `unlinkFhirPractitionerUser(id)` | `DELETE /{id}/user` | `<resource>:link` |
| `createFhirPatient(input, linkMe: true)` | `POST /patients?link_me=true` (self-signup) | `patient:create` |

`searchMy...` takes the same arguments and returns the same result as `searchFhir...`. These are a
fhir-server feature, so they work on the `internal` connector only; on any other the field answers
"not supported on the '<connector>' connector".

## Testing

```bash
uv run --with pytest python -m pytest tests -q     # no backend needed
uv run python scripts/live_check.py <token-file>   # against a running gateway and backend
```

`live_check.py` creates, reads, searches (every typed parameter and include), updates and deletes
one record of every resource on whichever connector the gateway is running with. It writes to the
backend, so point it at a test instance.

## Extending with another resource

A resource added to fhir-server needs no gateway code:

1. `uv run python scripts/sync_schemas.py` - copies the models and regenerates
   `app/schemas/fhir/resource_catalog.py` (name, path, search parameters, includes).
2. Add its key to `routes.enabled` in `configs/config.yaml`.
3. Add a payload for it to `PAYLOADS` in `scripts/live_check.py` and run the check on **both**
   `internal` and `medplum`.

Run step 1 again whenever a model or search parameter changes. Per-resource behaviour beyond the
shared shape goes in `app/gql/fhir/resource/extras.py`. The fhir-server half of "end to end" is in that
repo's `CLAUDE.md`.
