# 01 – The big picture

## What problem are we solving?

Hospitals store health data (patients, lab results, appointments...). The world agreed on a standard
way to describe that data called **FHIR** (say "fire"). FHIR version 4 ("R4") has about 150 kinds of
things, called **resources**. This project exposes **94** of them.

We have a backend, **fhir-server**, which stores the data and speaks FHIR over plain HTTP URLs (REST).
This project, **fhir-gql**, is a **gateway** (a front door) that sits in front of it and lets people
use **GraphQL** instead.

```
 your app / website
        │   GraphQL  (one URL: POST /graphql)
        ▼
  ┌───────────┐
  │  fhir-gql │   ← THIS project: login check, permission check, translation
  └───────────┘
        │   REST / FHIR JSON
        ▼
  fhir-server  (or Medplum, OpenEMR, Epic, Oracle Health...)
        │
        ▼
    database
```

## What is GraphQL, really?

With REST you have many URLs: `GET /patients/5`, `GET /organizations/7`, and so on. Each URL returns a
fixed blob of data.

With GraphQL there is **one URL**, and you send a small text that says *exactly which fields you want*:

```graphql
query {
  getFhirPatient(id: "10001") {
    id
    gender
    birthDate
  }
}
```

You get back only `id`, `gender` and `birthDate` – nothing more.

To make this work the server must publish a **schema**: a complete list of everything that can be
asked ("you can ask for `getFhirPatient`; it takes an `id`; it returns a thing with these fields…").
The schema is a *menu*. The client reads the menu, then orders from it.

## The problem: the menu is HUGE

Count what a schema for 94 FHIR resources needs:

* A **type** for every resource (`Patient`, `Observation`, ...) and for every sub-part
  (`HumanName`, `Address`, `CodeableConcept`, `Coding`, `Quantity`, ...). That is hundreds of types,
  each with dozens of fields.
* For every resource: **get by id, search, create, update, delete**. That is 5 operations × 94.
* Every search filter of every resource as an argument (Patient alone has dozens).

Writing that by hand would be **tens of thousands of lines**, and every time FHIR or fhir-server
changed, someone would have to edit all of it and would surely make mistakes.

## The idea: a cookie cutter, not 94 hand-made cookies

All 94 resources behave the **same way**:

* "get by id" always means: check permission → ask the backend `GET <path>/<id>` → return the answer.
* "search" always means: check permission → turn filters into `?name=x&_count=50` → ask the backend → unpack the result.
* and so on.

Only a few **facts** differ between resources: its name, its URL path, its filters, and what its data
looks like. So we write the behaviour **once** (the cookie cutter) and feed it the facts of each resource
(the dough).

```
  facts for Patient      ─┐
  facts for Observation  ─┤──►  [ ONE builder ]  ──►  getFhirPatient, searchFhirPatients, ...
  facts for Organization ─┤                            getFhirObservation, searchFhirObservations, ...
  ... 94 of them         ─┘                            ...
```

## The three ingredients, one more time

| Ingredient | Where it lives | What it answers |
|-----------|----------------|-----------------|
| **FHIR models** (Pydantic classes) | `app/schemas/fhir_resources/`, `app/schemas/fhir_datatypes/` | "What fields does a Patient have, and what type is each?" |
| **The catalog** | `app/schemas/resource_catalog.py` | "What is the resource called? Which URL? Which search filters? Which includes?" |
| **The builder code** | `app/gql/fhir_types.py`, `app/gql/resource/builder.py`, `app/gql/schema.py` | "Given the two above, make the GraphQL schema." |

The first two are **generated** (copied/extracted from fhir-server by a script). The third is
**hand-written**, but it contains **no resource names** – it works for any resource.

## The timeline: what happens when

There are three different moments in time. Mixing them up is the #1 source of confusion, so keep
them straight:

```
 ① "Sync time"            ② "Server start-up"                ③ "Request time"
 (a developer runs         (python imports app.gql.schema)    (a client sends a query)
  a script, rarely)
 ──────────────────       ──────────────────────────────     ────────────────────────────
 copy models from          build ALL GraphQL types,           check login → check permission →
 fhir-server;              queries, mutations from the        call the backend → shape the
 write the catalog.        models + catalog; freeze them      answer → return it.
                           into one schema object.
```

* **① Sync time** happens on a developer's laptop: `uv run python scripts/sync_schemas.py`.
  Details: [02](02-ingredients-and-sync.md).
* **② Start-up** happens every time the server boots. This is when "the GraphQL is generated". It
  takes a moment, then the schema is fixed in memory. Details: [03](03-types-from-models.md),
  [04](04-building-one-resource.md), [05](05-search-arguments.md), [06](06-composing-the-schema.md).
* **③ Request time** happens thousands of times a day. The schema is *already built*; requests just
  *use* it. Details: [07](07-life-of-a-request.md).

> **So when someone says "the GraphQL is auto-generated", they mean ②.** The schema is created in
> memory at start-up. There is no `schema.graphql` file checked into the repo that you edit.

## The tool we use: Strawberry

GraphQL needs a library. We use **Strawberry** (a Python library). Normally with Strawberry you write:

```python
@strawberry.type
class Person:
    name: str
    age: int
```

and Strawberry reads the class and publishes a GraphQL type `Person { name: String! age: Int! }`.

We do the same thing, but instead of typing the class by hand, **our code creates the class with
`type(...)` at runtime** and then hands it to Strawberry. Strawberry does not care *how* the class
came to exist. This trick (creating classes while the program runs) is used everywhere in the next
chapters, so don't be scared when you see `type("Name", (), {...})` – it just means "make a class
out of this dictionary of fields".

## One-paragraph summary

> A script copies the FHIR models from fhir-server and writes a catalog of the 94 resources. When the
> gateway starts, `app/gql/schema.py` reads `routes.enabled`, and for each enabled resource asks the
> builder to manufacture its queries and mutations. The builder builds the GraphQL types out of the
> Pydantic models (`fhir_types.py`), builds search arguments from the catalog (`search_args.py`),
> and glues everything together into one `strawberry.Schema`. At request time, each generated
> resolver checks permissions, asks a *translator* to build the right URL/body for the chosen
> *connector*, calls the backend, and returns the FHIR JSON, which the generated types read field by
> field.

Next: [02 – Ingredients and the sync script](02-ingredients-and-sync.md)
