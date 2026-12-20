# Project Rules

## Skills
- Before starting any operation, check if an appropriate skill exists for it. If a matching skill is available, use it — do not implement the operation manually.

## Current scope

All 94 FHIR R4 resources of fhir-server, on `internal` and `medplum`, plus read-only terminology queries (`app/gql/fhir/terminology.py`, enabled by `terminology` in `routes.enabled`). **There is no per-resource code:** `app/gql/fhir/resource/builder.py` builds every resource's get / search / create / update / delete from its entry in `app/schemas/fhir/resource_catalog.py`, and one translator class per connector serves them all. See `README.md` for the layout. `dev-docs/` is planning and research material, not a description of the code (its README says which parts are current).

Patient and Practitioner also have the user-link fields (`searchMy...`, `get...UserLink`, `link...User`, `unlink...User`, and `linkMe` on `createFhirPatient`): `ResourceExtras.user_link` / `link_on_create` in `app/gql/fhir/resource/extras.py`, `internal` connector only (see README, "Linking a user"). Any other fhir-server route that is not plain CRUD needs the same treatment.

## Adding/Changing a FHIR Resource — This Is Only Half

This gateway sits in front of `D:\code\work\projects\fhir-server` (sibling repo). When a resource (or a field or search parameter) is asked for **"end to end,"** that means both repos. This repo's half:

1. `uv run python scripts/sync_schemas.py` — copies `app/schemas/fhir/datatypes/` and `resources/` and regenerates `resource_catalog.py` from fhir-server's routers and search registries. All three are generated: never edit them by hand.
2. A new resource: add its key to `routes.enabled` and a payload to `PAYLOADS` in `scripts/live_check.py`.
3. Behaviour only one resource has goes in `app/gql/fhir/resource/extras.py`; do not add resource names to the builder.
4. `uv run --with pytest python -m pytest tests -q`, then `scripts/live_check.py` against **both** connectors.

**A resource/field is not done until it's been tested on both connectors, not just one.** `internal` and `medplum` have genuinely different wire conventions (e.g. PATCH: `internal` sends a plain partial-fields dict, `medplum` requires an RFC 6902 JSON Patch array via `app.connectors.medplum.json_patch.to_json_patch()` — this was silently broken until it was exercised against a live Medplum instance). Don't declare something complete on the strength of `internal` working alone. **Login is shared:** every external connector (medplum, openemr, epic, oracle_health) gets its token from `app/connectors/token_manager.py`, chosen per connector by `connectors.<name>.auth_method` in its YAML (`client_secret` or `private_key_jwt`); `internal` uses `token_passthrough` (forwards the caller's JWT, no manager). `openemr` (`app/connectors/openemr/`) is a third, read-mostly connector: signed-JWT login (RS384, system scopes), read-only (system scopes can't write; post/patch/delete answer 405 locally). `epic` (`app/connectors/epic/`) is the same: read-only Organization/Location. `openemr`, `epic` and `oracle_health` have their own translators for Organization and Location only; `translator_for()` refuses any other resource on them until one is written and listed in `translator_registry._SPECIFIC`.

## Rate limiting (`app/middleware/rate_limit.py`, `request_kind.py`)
- Limits are per user (JWT `sub`; the IP when signed out), in two budgets, read and write (`rate_limit` in `configs/config.yaml`). A REST call is judged by its HTTP method. Every GraphQL call is a POST, so GraphQL is judged by the OPERATION (`request_kind.py`): a query or subscription is a read, a mutation a write. Anything that cannot be judged safely (unparseable, several operations with no `operationName`, an oversized body, a batch containing a mutation) counts as a write. Judging by method alone once made every search spend the small write budget.
- **Known gap, to consider when it becomes a problem: the limiter counts REQUESTS, not their cost.** One GraphQL query can fan out into many calls to the FHIR server (deep `include`s, aliased searches, `count`/`total` on big result sets, several operations in one batch of up to 50), yet it costs one read. A client could stay within 200 reads a minute and still load the FHIR server heavily. The fix is a separate layer, not a bigger request limit: a query depth and complexity limit in the GraphQL schema (for example Strawberry's `QueryDepthLimiter`, or a field-cost extension), a cap on aliases and on `count` per request, and per-user concurrency limits. Not built yet; when adding it, keep the cost check out of this middleware (it needs the parsed schema, not just the document).

## Code Comments
- Every piece of code must have detailed comments explaining what it does, why it exists, and how it works. This includes functions, classes, methods, complex logic, configuration, and non-obvious decisions. Do not leave any code block without a comment.
