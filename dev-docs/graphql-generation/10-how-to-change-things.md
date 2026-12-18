# 10 – How to change things (recipes)

Practical "I want to..." answers. Commands are for the repo root, using `uv`.

## See what was generated

```bash
# the whole schema as GraphQL text (about 80,000 lines - redirect to a file)
uv run python -c "from app.gql.schema import schema; print(schema.as_str())" > schema.graphql

# counts
uv run python -c "
from app.gql.schema import schema
q = schema._schema.query_type.fields; m = schema._schema.mutation_type.fields
print(len(q), 'query fields,', len(m), 'mutation fields')
print([k for k in q if 'Organization' in k])"
```

Or run the server (non-production) and open **GraphiQL** at `/graphql`, then use the **Docs** panel.
Don't commit `schema.graphql`; it is a by-product, not a source.

## Recipe 1 – fhir-server changed (new field / new filter / new path)

1. Change and finish it in **fhir-server** (the sibling repo, `D:\code\work\projects\fhir-server`).
2. In fhir-gql: `uv run python scripts/sync_schemas.py`
   (copies the models, regenerates `resource_catalog.py`).
3. Run the tests: `uv run --with pytest python -m pytest tests -q`
4. Run `scripts/live_check.py` against **both** `internal` and `medplum`.
5. Restart the server. The schema rebuilds itself – there is nothing to write.

## Recipe 2 – add a whole new resource

1. Add the resource in fhir-server (router + search registry + model).
2. Run `scripts/sync_schemas.py` here. The catalog now has the new key.
3. Add the key to `routes.enabled` in `configs/config.yaml` (or use `all`).
4. Add an example payload to `PAYLOADS` in `scripts/live_check.py`.
5. Tests + live check on both connectors.

You write **no resolver, no type and no translator**. If an unknown key is in `routes.enabled`, the
server refuses to start and lists the valid names.

## Recipe 3 – hide a resource

Remove its key from `routes.enabled` and restart. It disappears from the schema (its types vanish
too, unless another enabled resource uses them).

## Recipe 4 – change how ALL resources behave (e.g. a new argument on every search)

Edit the generic code once:

* argument shared by all searches → `app/gql/search.py` (declare it) + `app/gql/resource/builder.py`
  (add it to the signature list) + `run_fhir_search` / `build_search_params` (use it);
* behaviour of get/create/update/delete → the resolvers in `builder.py`;
* how types look → `app/gql/fhir_types.py`.

It applies to all 94 resources immediately. Run the full tests; they cover many resources.

## Recipe 5 – a behaviour only one resource has

Use `app/gql/resource/extras.py` ([09](09-extras-and-special-cases.md)). **Do not** add `if
spec.key == "..."` to the builder.

## Recipe 6 – support another backend (connector)

1. A client under `app/connectors/<name>/` that satisfies `Connector` (login via
   `token_manager.py` with `auth_method`).
2. Register it in `app/connectors/registry.py`, add it to the selector in `app/di/core.py`, to the
   allowed values of `connectors.active` in `app/core/config.py`, and give it a YAML in
   `configs/connectors/`.
3. Either write one generic translator class (if it speaks standard FHIR for all resources) and add
   it to `_GENERIC`, or write per-resource translators and list them in `_SPECIFIC` in
   `app/connectors/translator_registry.py`.

## Debugging guide

| Symptom | Likely cause | Where to look |
|---------|--------------|----------------|
| Server won't start: `routes.enabled contains unknown resource(s)` | typo, or catalog not synced | `configs/config.yaml`, re-run sync |
| A field is missing from a type | the model doesn't have it | re-sync; check `app/schemas/fhir_resources/<x>.py` |
| A search argument is missing | the filter isn't in the catalog | fhir-server's search registry → re-sync |
| `403 Permission denied: x:read` | token lacks the permission | the JWT `permissions` claim; `permission_name` |
| `401` | missing/expired token | `get_context`, `get_current_user` |
| `501 ... is not supported on the 'epic' connector` | resource has no translator on that connector | `translator_registry._SPECIFIC` |
| `501 Linking a user ... not supported` | user-link feature on a non-`internal` connector | `_require_internal` |
| `422 Validation error` on create/update | data doesn't fit the FHIR model | `extensions.errors` in the response |
| Update works on `internal` but fails on `medplum` | patch format | `to_json_patch`, and clearing an element that doesn't exist |
| `searchFhir...` returns `warnings: ["unknown search parameter ..."]` | a filter the backend ignored | check spelling; backend support |
| An update can't clear a field | you sent nothing instead of `null` | UNSET vs None, [03](03-types-from-models.md) |
| Query rejected by GraphQL before resolvers run | schema mismatch with the query | GraphiQL Docs panel |

## Rules to remember

* **Never edit** `app/schemas/fhir_datatypes/`, `app/schemas/fhir_resources/` or
  `app/schemas/resource_catalog.py`. Run the sync script.
* **Never put resource names in `builder.py`.** Use `extras.py`.
* **Done means tested on both connectors**, not just `internal`.
* **Comment your code** thoroughly (a project rule): what it does, why it exists, how it works.
* The schema is **built at start-up**; configuration and catalog changes need a restart.

## Where the tests are

| Test file | Covers |
|-----------|--------|
| `tests/test_fhir_types.py` | model → GraphQL type generation |
| `tests/test_fhir_graphql.py` | queries and mutations end to end (with a fake connector) |
| `tests/test_resources.py` | many resources through the generic builder |
| `tests/test_routes_all.py` | `routes.enabled: [all]` |
| `tests/test_user_link.py` | Patient/Practitioner user-link operations |
| `tests/test_terminology.py` | terminology queries |
| `tests/test_error_translation.py` | `translate_errors` |
| `tests/test_capability.py` | `/metadata` CapabilityStatement matches the schema |

Next: [11 – Glossary](11-glossary.md)
