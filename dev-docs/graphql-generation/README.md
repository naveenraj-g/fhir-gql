# How the GraphQL API is generated (explained simply)

This folder explains, step by step, how this project creates its GraphQL API.

**The short answer:** nobody writes the GraphQL API by hand. A small amount of code **builds it
automatically while the server starts**, using three ingredients:

1. **The FHIR models** – a big pile of Python classes that describe what a `Patient`, `Observation`,
   `Organization`, ... looks like. (Copied from the `fhir-server` project.)
2. **The catalog** – a list of 94 entries, one per resource, saying "this resource is called X, lives
   at URL Y and can be searched by these filters". (Also generated from `fhir-server`.)
3. **The builder** – a few hundred lines of Python that read (1) and (2) and *manufacture* GraphQL
   types, queries and mutations.

So there are **no files like `patient_query.py` or `observation_query.py`**. One machine makes them
all. That is the main idea of this whole folder.

## Reading order

Read them in this order. Each file builds on the one before it.

| # | File | What you learn |
|---|------|----------------|
| 1 | [01-big-picture.md](01-big-picture.md) | The whole system in one story, with pictures. Start here. |
| 2 | [02-ingredients-and-sync.md](02-ingredients-and-sync.md) | Where the models and the catalog come from, and the `sync_schemas.py` script. |
| 3 | [03-types-from-models.md](03-types-from-models.md) | How Python models turn into GraphQL types (`app/gql/fhir_types.py`). |
| 4 | [04-building-one-resource.md](04-building-one-resource.md) | How the builder makes `getFhirPatient`, `searchFhirPatients`, `createFhirPatient`... (`app/gql/resource/builder.py`). |
| 5 | [05-search-arguments.md](05-search-arguments.md) | How every search filter becomes a GraphQL argument. |
| 6 | [06-composing-the-schema.md](06-composing-the-schema.md) | How 94 little pieces are glued into one schema (`app/gql/schema.py`) and how `routes.enabled` switches resources on and off. |
| 7 | [07-life-of-a-request.md](07-life-of-a-request.md) | What happens, step by step, when someone sends a query. |
| 8 | [08-connectors-and-translators.md](08-connectors-and-translators.md) | How the same query talks to different backends (internal, Medplum, ...). |
| 9 | [09-extras-and-special-cases.md](09-extras-and-special-cases.md) | The few resources that are special (user links, Location distance, AuditEvent). |
| 10 | [10-how-to-change-things.md](10-how-to-change-things.md) | Recipes: add a resource, change behaviour, debug, and what NOT to do. |
| 11 | [11-glossary.md](11-glossary.md) | Every unusual word, explained like you are ten. |

## The map of the code

```
fhir-server (sibling repo)                     fhir-gql (this repo)
─────────────────────────                      ─────────────────────────────────────────────
Pydantic models   ──┐
Routers + search  ──┼── scripts/sync_schemas.py ──►  app/schemas/fhir_datatypes/      (copied)
registries          │                                app/schemas/fhir_resources/      (copied)
                    └──────────────────────────────► app/schemas/resource_catalog.py  (generated)

                                                     app/gql/fhir_types.py            models → GraphQL types
                                                     app/gql/resource/builder.py      catalog entry → queries + mutations
                                                     app/gql/resource/search_args.py  search params → arguments
                                                     app/gql/resource/extras.py       special cases
                                                     app/gql/search.py                shared search pieces
                                                     app/gql/schema.py                glue everything → the schema
                                                     app/gql/context.py / permissions.py / errors.py   login, RBAC, errors
                                                     app/connectors/…                 talk to the real backend
```

## Facts to keep in mind

* With the checked-in `configs/config.yaml`, the schema ends up with roughly **200 query fields,
  280 mutation fields, 500 output types and 485 input types** (about 80,000 lines if printed as
  GraphQL text). You can print it yourself – see [10-how-to-change-things.md](10-how-to-change-things.md).
* Files in `app/schemas/fhir_datatypes/`, `app/schemas/fhir_resources/` and
  `app/schemas/resource_catalog.py` are **generated. Never edit them by hand.**
* GraphQL is the **only** transport. There is no REST layer in this gateway.
* This folder describes the code as it is now. The older notes in `dev-docs/` (`01`–`17`) are
  planning and research material and can be out of date.
