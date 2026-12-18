# 07 – Life of a request

Chapters 03–06 happened **once, at start-up**. This chapter follows **one query** after the schema
already exists. The schema is a *menu*; now someone is *ordering*.

We'll follow this request:

```http
POST /graphql
Authorization: Bearer eyJhbGciOi...

{ "query": "query { getFhirOrganization(id: \"7\") { id name } }" }
```

## The journey at a glance

```
 client
   │  1. HTTP POST /graphql  (with a JWT)
   ▼
 FastAPI app  ── middleware: logging, rate limit, security headers, CORS (app/main.py, app/middleware)
   ▼
 GraphQLRouter (Strawberry)
   │  2. get_context(request)         ← LOGIN CHECK  (app/gql/context.py)
   │  3. parse + validate the query against the schema     (Strawberry / graphql-core)
   │  4. call the resolver for getFhirOrganization
   ▼
 resolver `read`  (generated, app/gql/resource/builder.py), wrapped by translate_errors
   │  5. require_gql_permission(...)  ← "may they?"  (app/gql/permissions.py → app/auth/rbac.py)
   │  6. get_container(info).core.fhir_client()   ← pick the connector (app/di/core.py)
   │  7. translator_for(spec)                      ← pick the translator (translator_registry.py)
   │  8. connector.get(path)                       ← HTTP call to the real backend
   ▼
 backend (fhir-server / Medplum / ...)
   │  9. FHIR JSON
   ▼
 back in the resolver: translator.from_wire(raw) → a dict
   │ 10. Strawberry walks the requested fields; each generated field "reader" does dict.get(...)
   ▼
 JSON answer to the client:  {"data":{"getFhirOrganization":{"id":"7","name":"Acme Clinic"}}}
```

## Step 1 – the HTTP request arrives

`app/main.py` builds a FastAPI app and mounts `graphql_router` at `/graphql`. Before the GraphQL
router sees anything, normal middleware runs (access logging, rate limiting, security headers,
CORS). These are not GraphQL-specific.

## Step 2 – the context and the login check (`app/gql/context.py`)

For every request Strawberry calls `get_context(request)`:

```python
is_ide_page_load = request.method == "GET" and "query" not in request.query_params
if not is_ide_page_load:
    payload = await get_current_user(request)        # verify the JWT, raises 401 if bad
    bind_actor(request, payload.get("sub"), payload.get("org_id"))   # add user to log lines
return GraphQLContext()
```

* **Real operations** must carry a valid **JWT** (a signed login token). `get_current_user` checks
  the signature and expiry, and stores the decoded token on `request.state.user` (and the raw token
  on `request.state.token`).
* The only exception is the bare `GET /graphql` that loads the GraphiQL playground page (a browser
  can't send headers when navigating). Together with `allow_queries_via_get=False`, there is no way
  to *run* a query without a token.
* **WebSockets** (subscriptions) are not authenticated here, because browsers can't send headers on a
  WebSocket; the token arrives later in the `connection_init` message and subscription resolvers use
  `authenticate_gql_subscription` instead.

## Step 3 – Strawberry parses and validates

Strawberry (really `graphql-core` underneath) checks the query text against the schema built at
start-up: does `getFhirOrganization` exist? Is `id` supplied? Does `FhirOrganizationType` have
`name`? Anything wrong is rejected with a GraphQL error **before** any of our code runs. This is the
benefit of having a precise schema.

## Step 4 – the resolver runs

Strawberry calls the `read` function from [chapter 04](04-building-one-resource.md) (wrapped by
`translate_errors`, see Step 11), passing the arguments as keywords (`id="7"` ends up in `kwargs`).

## Step 5 – permission check (RBAC)

```python
actor = require_gql_permission(info, permission_name(spec.key), "read")   # → "organization:read"
```

`require_gql_permission` reads the decoded JWT and calls `check_permission`
(`app/auth/rbac.py`):

```python
if f"{resource}:{action}" not in user.get("permissions", []):
    raise HTTPException(403, f"Permission denied: {resource}:{action}")
return AuthUser(sub=..., org_id=..., token=...)
```

So the JWT carries a list like `["organization:read", "patient:read", "patient:create"]`. A user
without `organization:read` gets a 403 **before** anything is sent to the backend.

*(RBAC = Role-Based Access Control: "what is this person allowed to do?")*

The result is an `AuthUser` ("the actor") used for the rest of the request.

> **Authentication vs authorization.** Step 2 asks *"who are you?"* (authentication, 401 on
> failure). Step 5 asks *"are you allowed to do this?"* (authorization, 403 on failure).

## Step 6 – get the connector

```python
connector = get_container(info).core.fhir_client()
```

`get_container` fetches the app's dependency-injection container (`request.app.container`).
`core.fhir_client` is a **Selector** (`app/di/core.py`) that picks one connector based on
`connectors.active` in the config (`internal`, `medplum`, `openemr`, `epic`, `oracle_health`). It's
created once and reused (a connection pool), so we don't open a new connection per request. More in
[08](08-connectors-and-translators.md).

## Step 7 – get the translator

```python
translator = translator_for(spec)
```

The translator knows **this backend's conventions for this resource**: what the URL is, how a
partial update is encoded, etc. For `internal`, the path for Organization 7 is `/organizations/7`.
For `medplum` it is `/Organization/7`.

## Step 8 – call the backend

```python
raw = await connector.get(translator.item_path("7"), accept=translator.accept, actor=actor)
```

The connector sends the HTTP request with `httpx` and the right credentials:

* **internal** forwards *the caller's own JWT* (`token_passthrough`), because fhir-server trusts the
  same identity provider.
* **medplum/openemr/epic/oracle_health** log in **as the gateway itself** (client secret or signed
  JWT), fetching and caching a token in `app/connectors/token_manager.py`.

If the response is 4xx/5xx the connector raises an `HTTPException` (an `UpstreamHTTPException`,
keeping the backend's OperationOutcome).

## Step 9 and 10 – answer back and shaping

The backend returns FHIR JSON, e.g. `{"resourceType":"Organization","id":"7","name":"Acme Clinic", ...}`.
`translator.from_wire(raw)` returns it (a no-op for the current generic translators).

The resolver returns that **dict**. Strawberry then walks only the fields the client asked for
(`id`, `name`). For each, the generated `_reader` ([chapter 03](03-types-from-models.md)) does
`root.get("id")`, `root.get("name")`. Fields the client did not ask for are never touched — that is
GraphQL's "give me only what I want".

## Step 11 – errors on the way (`app/gql/errors.py`)

Every generated resolver is wrapped by `translate_errors`. It catches:

| Exception | Where it comes from | GraphQL error |
|-----------|--------------------|---------------|
| `HTTPException` | 403 from RBAC, 501 "not supported", or a backend 4xx/5xx | message + `extensions.code = <status>`; if the backend sent a FHIR `OperationOutcome`, it is also in `extensions.operationOutcome` |
| `AppError` | the app's own error base class | message + `extensions.code` |
| `pydantic.ValidationError` | create/update data failing the model | `"Validation error"`, code **422**, plus `extensions.errors` (the list) |

Anything else is **not caught**, so real bugs still show up in logs instead of being hidden.

Example error:

```json
{"errors":[{"message":"Permission denied: organization:read","extensions":{"code":403}}],
 "data":null}
```

## A mutation, for comparison

`createFhirOrganization(input: {...})`:

1. `get_context` (login) → 2. Strawberry validates the **input object** against `FhirOrganizationInput`
(wrong field names/types are rejected here) → 3. `require_gql_permission(..., "create")` →
4. `input_to_dict` (input object → FHIR dict) → 5. `Organization.model_validate(data)` (stricter FHIR
rules) → 6. `translator.to_wire_create(data)` adds `"resourceType": "Organization"` →
7. `connector.post(path, body)` → 8. the created resource comes back and is read by the output type.

Two layers of validation protect the backend: GraphQL's type check, then Pydantic's model check.

## Logging

`GqlLoggingExtension` (`app/gql/logging.py`) writes one log line per operation. With
`logging.debug_payloads: true` more detail is logged, but that can include patient data (PHI), so
it is for **local development only**.

Next: [08 – Connectors and translators](08-connectors-and-translators.md)
