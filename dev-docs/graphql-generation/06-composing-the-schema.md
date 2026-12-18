# 06 – Composing the schema (gluing it all together)

File: `app/gql/schema.py`

So far we know how to make the pieces for **one** resource. Now we need **one schema** containing
all of them. This file does it, and it runs **when the module is imported** (i.e. at server
start-up).

## The root types

A GraphQL schema has special "root" types:

* **Query** – everything you can *read*.
* **Mutation** – everything that *changes* data.
* **Subscription** – live streaming updates (here only a small test one).

All 94 resources' fields must be **inside the single `Query` type**, and all their mutations inside
the single `Mutation` type. But we built them as separate small classes (mixins). The trick is
**multiple inheritance**.

## Mixins by inheritance

A class that inherits from several classes gets **all their attributes**.

```python
class FhirPatientQuery:      # has getFhirPatient, searchFhirPatients
class FhirObservationQuery:  # has getFhirObservation, searchFhirObservations

class Query(FhirPatientQuery, FhirObservationQuery):
    ...                       # automatically has all four fields
```

`_compose` does exactly that, with `type(name, bases, dict)` because the list of bases is only
known at run time:

```python
query_bases, mutation_bases = [], []
for name in enabled:
    query_mixin, mutation_mixin = build_resource(CATALOG[name])    # chapter 04
    query_bases.append(query_mixin)
    mutation_bases.append(mutation_mixin)

query = strawberry.type(type("Query", (*query_bases, TestQuery), {"__doc__": "..."}))
mutation = strawberry.type(type("Mutation", tuple(mutation_bases), {...})) if mutation_bases else None
```

Strawberry sees a `Query` class that inherits ~94 mixins and publishes the union of all their fields.

## Which resources? `routes.enabled`

Not every catalog resource has to be in the schema. `configs/config.yaml` has:

```yaml
routes:
  enabled:
    - patient
    - observation
    - organization
    ...
    - terminology
```

`_enabled_resources()` reads it:

```python
enabled = [name for name in dict.fromkeys(settings.routes.enabled)   # de-duplicate, keep order
           if name not in _NON_RESOURCE_ROUTES]
unknown = [name for name in enabled if name not in CATALOG]
if unknown:
    raise RuntimeError(f"routes.enabled contains unknown resource(s) {unknown}; valid names: ...")
```

Rules:

* A name **not listed** is **not in the schema**. (You can run a tiny gateway with 3 resources.)
* An **unknown name** (typo) stops the server at start-up with a clear message. It fails early
  instead of silently missing a resource.
* Three special names are **not resources** and are skipped by this loop
  (`_NON_RESOURCE_ROUTES`): `terminology` (adds the terminology queries, see below),
  `fhir_profile` and `fhir_validate` (fhir-server features without a GraphQL counterpart; accepted
  and ignored so the **same list can be shared** between the two services).
* `routes.enabled: [all]` expands to every catalog resource plus terminology
  (`RoutesConfig` in `app/core/config.py`, tested in `tests/test_routes_all.py`).
* Restart required; the schema is built once.

## Extra pieces mixed in

* **`TestQuery`** (`app/gql/test_subscription.py`) – always added. GraphQL requires a Query type
  with at least one field, so even an empty `routes.enabled` gives a valid schema (`hello`).
* **`TerminologyQuery`** (`app/gql/terminology.py`) – added only if `"terminology"` is in
  `routes.enabled`. It is **hand-written** (not generated) because terminology isn't a FHIR resource:
  it is a few read-only queries (`searchTerminologyConcepts`, `lookupTerminologyConcept`,
  `validateTerminologyCode`, ...) that forward to fhir-server's terminology service.
* **`Subscription`** – built from `TestSubscription`.

## Creating the schema object

```python
Query, Mutation = _compose(_enabled_resources())

schema = strawberry.Schema(query=Query, mutation=Mutation, subscription=Subscription,
                           extensions=[GqlLoggingExtension])
```

`strawberry.Schema(...)` is the moment Strawberry walks the whole tree of types, checks that
everything is consistent, and builds the final **graphql-core** schema. If two types had the same
name but different shapes, or a field had no type, it would fail **here**, at start-up, not later
in front of a user.

`GqlLoggingExtension` writes one log line per operation.

## Mounting it in the web app

```python
graphql_router = GraphQLRouter(
    schema,
    context_getter=get_context,
    graphql_ide="graphiql" if settings.ENVIRONMENT != "production" else None,
    allow_queries_via_get=False,
)
```

`app/main.py` includes `graphql_router` under the prefix `/graphql` of a FastAPI app.

* `context_getter=get_context` – runs on every request to build the *context* (it also does the
  login check, see [07](07-life-of-a-request.md)).
* `graphql_ide` – **GraphiQL**, the in-browser playground, is served at `GET /graphql` in
  development and **disabled in production** so the schema isn't advertised publicly.
* `allow_queries_via_get=False` – **a security setting, not style.** Login is checked inside
  `get_context`, which deliberately lets a bare `GET /graphql` through (a browser can't attach an
  `Authorization` header when opening the GraphiQL page). If operations could also run through
  `GET /graphql?query=...`, someone could skip the login. So operations are POST-only.

## Order of events at start-up

```
python imports app.main
 └─ imports app.gql.schema
      ├─ imports app.schemas.resource_catalog   (CATALOG exists)
      ├─ imports app.gql.resource               (the builder)
      │       └─ imports app.schemas.fhir_resources (the models)
      ├─ _enabled_resources()                   reads routes.enabled, checks names
      ├─ _compose(...)
      │     for each enabled resource:
      │        build_resource(spec)
      │           ├─ output_type(model), input_type(model)  → generate GraphQL types (ch. 03)
      │           ├─ search_arguments(spec, model)           → typed filters (ch. 05)
      │           ├─ _result_type(...)                       → SearchResult type (ch. 04)
      │           └─ fields → Fhir<Type>Query / Fhir<Type>Mutation mixins
      │     type("Query", (*mixins, TestQuery), ...)  /  type("Mutation", (*mixins,), ...)
      └─ strawberry.Schema(...)                 final schema, validated
```

After this the schema is just an object in memory. Nothing is regenerated per request.

## Seeing the result

Print the whole schema as GraphQL text:

```bash
uv run python -c "from app.gql.schema import schema; print(schema.as_str())"
```

With the checked-in config this is about 80,000 lines – 500 object types, 485 input types, 200
query fields and 280 mutation fields. Or run the server and open GraphiQL at
`http://localhost:<port>/graphql` (non-production) and use the "Docs" side panel.

Next: [07 – Life of a request](07-life-of-a-request.md)
