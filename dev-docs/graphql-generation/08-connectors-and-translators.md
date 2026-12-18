# 08 – Connectors and translators

The same GraphQL schema can be served by **different backends**. This chapter explains the two
small layers that make that possible, so the generated GraphQL code never has to know which backend
is live.

## The two layers

| Layer | Question it answers | Where |
|-------|---------------------|-------|
| **Connector** | *How do I send an HTTP request to this system and log in?* | `app/connectors/<name>/client.py` |
| **Translator** | *For this resource on this system, what are the URL, the patch format, etc.?* | `app/connectors/<name>/translators/` |

> **Analogy:** The connector is the **phone line** (dialling and identifying yourself). The
> translator is the **interpreter** (the same sentence, said in each country's way).

## Picking the backend: one line of config

`configs/config.yaml`:

```yaml
connectors:
  active: internal      # internal | medplum | openemr | epic | oracle_health
```

Each backend's own settings (URL, how to log in) are in `configs/connectors/<name>.yaml`. Real
secrets (client secrets, keys) come from environment variables, **never** from checked-in YAML.

Changing `active` and restarting is **all** it takes to point the same GraphQL API at another
backend.

## The connector

All connectors satisfy one **Protocol** (`app/connectors/base.py`) — "anything with these methods
counts":

```python
class Connector(Protocol):
    async def post(self, path, data, actor, accept=None, inject_audit=True) -> dict
    async def get(self, path, params=None, accept=None, actor=None) -> dict
    async def patch(self, path, data, actor, accept=None, inject_audit=True) -> dict
    async def delete(self, path, actor=None) -> None
    async def aclose(self) -> None
```

Registered in `app/connectors/registry.py`:

```python
CONNECTORS = {"internal": InternalConnector, "medplum": MedplumConnector,
              "openemr": OpenEmrConnector, "epic": EpicConnector,
              "oracle_health": OracleHealthConnector}
```

and chosen at run time by `providers.Selector` in `app/di/core.py` (one singleton per connector, so
the HTTP connection pool is reused).

### How they log in

| Connector | Login | Notes |
|-----------|-------|-------|
| `internal` | `token_passthrough`: forwards **the caller's own JWT** | fhir-server trusts the same identity provider. Also adds `created_by` / `updated_by` audit fields on writes unless told not to. |
| `medplum` | `client_secret` or `private_key_jwt` | Gateway logs in as itself; the caller's JWT is **not** forwarded. Retries once with a fresh token on a 401. PATCH uses `Content-Type: application/json-patch+json`. |
| `openemr` | signed JWT (RS384, system scopes) | **Read-only**: write calls answer 405 locally. |
| `epic` | signed JWT (SMART Backend Services) | **Read-only**. |
| `oracle_health` | client secret or signed JWT, by config | |

Every external connector gets its token from the shared `app/connectors/token_manager.py`, chosen
per connector by `auth_method` in its YAML. It fetches a token, caches it, and refreshes it when it
expires.

### Errors

When a backend answers 4xx/5xx, the connector raises an `HTTPException` whose detail is the backend's
message. If the body is a FHIR `OperationOutcome` (the standard error format) it is **also kept
whole** in `UpstreamHTTPException.operation_outcome` (`app/connectors/outcome.py`) so the GraphQL
error can include it in `extensions.operationOutcome` ([07](07-life-of-a-request.md)).

## The translator

Contract (`ResourceWireTranslator` in `app/connectors/base.py`):

```python
accept: str | None              # Accept header to send (or None)
item_path(resource_id) -> str   # path for get-by-id / patch / delete
list_path() -> str              # path for search / create
search_params(**search) -> dict # arguments → query parameters
from_wire(raw) -> dict          # backend response → canonical FHIR
to_wire_create(data) -> dict    # canonical FHIR → POST body
to_wire_patch(data) -> dict | list   # supplied elements → PATCH body
```

"Canonical" = genuine FHIR R4 JSON, the shape of our models. The GraphQL layer only ever talks
canonical FHIR; the translator converts at the edge.

### One class for all 94 resources: `internal` and `medplum`

Because both speak FHIR R4, one translator class each handles **every** resource. It is built from the
catalog entry: `InternalResourceTranslator(spec)`.

The real differences are tiny:

| | `internal` | `medplum` |
|---|-----------|-----------|
| item path | `<spec.path>/<id>` e.g. `/organizations/7` (fhir-server's own paths from the catalog) | `/<ResourceType>/<id>` e.g. `/Organization/7` |
| list path | `/organizations` | `/Organization` |
| create body | `{"resourceType": ..., **data}` | same |
| **PATCH body** | the plain dict of supplied elements (merge-patch) | an **RFC 6902 JSON Patch array** |
| extras | `/me` and `/{id}/user` paths for user links | – |

### The PATCH difference (the classic trap)

Update with `{"name": "New Name", "partOf": null}`:

* `internal` receives `{"name": "New Name", "partOf": null}` (null means "clear it").
* `medplum` needs:

```python
def to_json_patch(data):
    return [{"op": "remove", "path": f"/{key}"} if value is None
            else {"op": "add", "path": f"/{key}", "value": value}
            for key, value in data.items()]
# → [{"op":"add","path":"/name","value":"New Name"}, {"op":"remove","path":"/partOf"}]
```

`add` is used (not `replace`) because RFC 6902 `add` on an existing member replaces it, while
`replace` fails if the member doesn't exist yet. `remove` of a missing path is an error in the
standard, so clients should only clear elements the record actually has.

This was once silently broken: Medplum rejected a plain body with "Invalid patch body", and it only
got found by testing on a live Medplum. **That is why every change must be tested on both
connectors.**

### Resource-by-resource translators: openemr, epic, oracle_health

These backends are only checked for **Organization and Location**, each with its own translator
class. `translator_for` (`app/connectors/translator_registry.py`) decides:

```python
def translator_for(spec):
    connector = settings.connectors.active
    if connector in _GENERIC:                    # internal, medplum
        return _GENERIC[connector](spec)
    translator = _SPECIFIC.get(connector, {}).get(spec.key)
    if translator is None:
        raise HTTPException(501, f"{spec.resource_type} is not supported on the '{connector}' connector.")
    return translator
```

So asking for a Patient on Epic gives a clear **501 "not supported"** GraphQL error rather than a
request the backend was never tested with. To support another resource there: write a translator in
`app/connectors/<name>/translators/` and add it to `_SPECIFIC`.

Note that the **schema still contains** the Patient fields no matter which connector is active (the
schema is built from the catalog, not from the connector). Support is decided at **request time**.

### Search is shared

`app/connectors/fhir_search.py` (`build_search_params`, `parse_searchset`) is used by both generic
translators, because both backends speak the same FHIR R4 search. See [05](05-search-arguments.md).

## The whole stack, bottom to top

```
 generated resolver      (builder.py)           "read Organization 7"
        │ asks
 translator_for(spec)    (translator_registry)  → InternalResourceTranslator / MedplumResourceTranslator / ...
        │ gives path "/organizations/7"
 connector (from DI)     (registry + di/core)   → InternalConnector / MedplumConnector / ...
        │ logs in, sends HTTP
 backend                                        fhir-server / Medplum / ...
```

Next: [09 – Extras and special cases](09-extras-and-special-cases.md)
