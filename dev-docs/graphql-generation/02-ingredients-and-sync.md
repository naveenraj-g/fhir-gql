# 02 – The ingredients and the sync script

Before any GraphQL can be built, we need the raw ingredients. This chapter is about **where they
come from** and **what they look like**.

## Ingredient 1: the FHIR models

### What they are

Open `app/schemas/fhir_resources/organization.py`. It contains (shortened):

```python
class Organization(DomainResource):
    "A formally or informally recognized grouping of people or organizations ..."

    resourceType: Literal["Organization"] | None = Field(None, description="...")
    identifier: list[Identifier] | None = Field(None, description="...")
    active: Boolean | None = Field(None, description="...")
    name: String | None = Field(None, description="A name associated with the organization. ...")
    address: list[Address] | None = Field(None, description="...")
    partOf: Reference | None = Field(None, description="...")
    contact: list[OrganizationContact] | None = Field(None, description="...")
    ...

class OrganizationContact(BackboneElement):
    purpose: CodeableConcept | None = ...
    name: HumanName | None = ...

class OrganizationPatch(Organization):
    "Merge-patch variant: every top-level element is optional ..."
```

These are **Pydantic** classes. Pydantic is a Python library where you describe the shape of data
using type hints, and it can check ("validate") whether some data matches that shape.

Think of each model as a **form with boxes**: "name: text", "address: a list of Address forms",
"partOf: a Reference form".

### The pieces

There are two folders:

| Folder | Contents |
|--------|----------|
| `app/schemas/fhir_datatypes/` | The small reusable building blocks: `HumanName`, `Address`, `Coding`, `CodeableConcept`, `Reference`, `Identifier`, `Quantity`, `Period`, `Extension`, plus the primitives (`String`, `Boolean`, `Id`, `Uri`, ...). Used by *many* resources. |
| `app/schemas/fhir_resources/` | One file per resource (`patient.py`, `observation.py`, ...) and `base.py` with `DomainResource`, the shared top part every resource has (`id`, `meta`, `text`, `extension`, ...). |

Every resource file has up to three kinds of classes:

* `Organization` – the resource itself.
* `OrganizationContact` etc. – **backbone elements**, the nested sub-forms that only this resource uses.
* `OrganizationPatch` – a copy of the resource used for **updates** (everything optional).

### Why Pydantic models and not GraphQL types directly?

Because fhir-server **already has them**. They are generated there from HL7's official FHIR JSON
Schema. We reuse them so that the GraphQL types always match the real FHIR definition, and so that
the descriptions people read in GraphiQL are HL7's own words.

## Ingredient 2: the catalog

### What it is

`app/schemas/resource_catalog.py` is a Python file (about 10,000 lines) with one big dictionary:

```python
CATALOG: dict[str, ResourceSpec] = {
    "account": ResourceSpec(
        key="account",
        resource_type="Account",
        path="/accounts",
        params=(
            SearchParamSpec(name="identifier", type="token",
                            description="Account number",
                            example="https://fhir-server.dev/fhir/identifier-system/account|ACC-1"),
            SearchParamSpec(name="owner", type="reference", description="Entity managing the Account",
                            example="190001", targets=("Organization",)),
            ...
        ),
        includes=("Account:owner", "Account:patient", ...),
        revincludes=(...),
    ),
    "allergy_intolerance": ResourceSpec(...),
    ...  # 94 entries
}
```

### The shape of one entry (`ResourceSpec`)

Defined by hand in `app/schemas/resource_spec.py`:

| Field | Meaning | Example |
|-------|---------|---------|
| `key` | snake_case name. Used for permissions (`patient:read`) and in `routes.enabled`. | `"episode_of_care"` |
| `resource_type` | The real FHIR name. Names the model and the GraphQL types. | `"EpisodeOfCare"` |
| `path` | fhir-server's URL for the collection. | `"/episodes-of-care"` |
| `params` | Every search filter except `_id` and `_lastUpdated`. | see below |
| `includes` | Allowed `_include` values. | `("Location:organization",)` |
| `revincludes` | Allowed `_revinclude` values. | |

Each search filter is a `SearchParamSpec`:

| Field | Meaning |
|-------|---------|
| `name` | FHIR name, e.g. `address-city` |
| `type` | `string`, `token`, `reference`, `date`, `number`, `quantity`, `uri`, `special`, `composite` |
| `description` | Human text, shown to API users |
| `example` | Example value |
| `targets` / `any_target` | For `reference` filters: which resource types it may point to |

The catalog is **just facts** – a phone book of resources. There is no logic in it.

## How do we get them? `scripts/sync_schemas.py`

Neither ingredient is typed by a human in this repo. One script produces both:

```
uv run python scripts/sync_schemas.py            # looks for ../fhir-server next to this repo
uv run python scripts/sync_schemas.py D:\path\to\fhir-server   # or give the path
```

It does two jobs.

### Job 1 – copy the models

```python
def _copy_models(server, target):
    for package in ("fhir_datatypes", "fhir_resources"):
        shutil.rmtree(target / package, ignore_errors=True)   # delete the old copy first
        shutil.copytree(server / "app/schemas" / package, target / package, ...)
```

It deletes the old copy and copies the new one. Deleting first matters: if a file was removed in
fhir-server, it disappears here too (no stale leftovers).

The files are copied **unchanged** and keep the same module path (`app.schemas.fhir_resources...`),
which is why they need no edits.

### Job 2 – write the catalog

This is the clever part. The catalog facts (paths, search filters) exist only *inside running
fhir-server code*. So the script:

1. **Starts a Python process inside fhir-server's own environment**
   (`uv run python -c "<a small program>"` with `cwd=fhir-server`).
2. That small program imports fhir-server's code and walks over every router
   (`discover_routers()`), and for each one loads its **search registry**
   (`app.repository.<key>.search`).
3. For each resource it collects: key, resource type, URL prefix, every search parameter
   (name, type, description, example, targets), and the include / revinclude lists. It skips the
   common params `_id` and `_lastUpdated` because the gateway declares those once for everybody.
4. It prints **one line of JSON** starting with the marker `CATALOG:`. (The marker is there so that
   any other log lines fhir-server prints don't confuse the script.)
5. Back in fhir-gql, `sync_schemas.py` finds that line, parses the JSON, and **renders it as Python
   source code** (`_render`), writing the whole `resource_catalog.py` file with a header that says
   "GENERATED… Do not edit".
6. It runs `ruff format` on the file to make it pretty (optional – the file is valid even without it).

```
fhir-server code  ──(runs inside its venv)──►  JSON line "CATALOG:[...]"
                                                      │
                                       sync_schemas.py parses + renders
                                                      ▼
                                       app/schemas/resource_catalog.py
```

Because the catalog is taken from fhir-server's *real* routers and search registries, the gateway
**cannot disagree** with the backend about a URL or a search parameter name.

## When do you run the script?

Whenever fhir-server changes one of these:

* a model (a field added to a resource),
* a router (new resource, changed path),
* a search parameter (new filter).

Then restart fhir-gql; the schema is rebuilt from the new files automatically.

## Rules

* **Never hand-edit** `fhir_datatypes/`, `fhir_resources/` or `resource_catalog.py`. The next sync
  overwrites your edit. Change fhir-server instead and re-run the script.
* `resource_spec.py` (the *shape* of a catalog entry) **is** hand-written and can be edited.
* A new resource also needs: its key added to `routes.enabled` in `configs/config.yaml`, and a
  payload in `scripts/live_check.py` (see [10](10-how-to-change-things.md)).

Next: [03 – Types from models](03-types-from-models.md)
