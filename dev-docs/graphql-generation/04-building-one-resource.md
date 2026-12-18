# 04 – Building one resource (queries and mutations)

File: `app/gql/resource/builder.py`

This is the heart of the system. Its public function is tiny:

```python
def build_resource(spec: ResourceSpec) -> tuple[type, type]:
    """The (Query mixin, Mutation mixin) of one resource."""
    return _query_type(spec), _mutation_type(spec)
```

Give it one catalog entry. It gives back **two classes**:

* a **Query mixin** – a class whose attributes are GraphQL query fields for this resource,
* a **Mutation mixin** – the same for mutations.

"Mixin" just means "a piece that will later be mixed into a bigger class" (chapter 06).

## What it produces for a resource called `Observation`

| GraphQL field | Kind | What it does |
|---------------|------|--------------|
| `getFhirObservation(id)` | query | read one by id |
| `searchFhirObservations(...)` | query | FHIR R4 search: matches, includes, total, paging, warnings |
| `createFhirObservation(input)` | mutation | create |
| `updateFhirObservation(id, input)` | mutation | partial update |
| `deleteFhirObservation(id)` | mutation | delete (returns `true`) |

Some resources get a few more (see [09](09-extras-and-special-cases.md)).

## The naming rules (`names_for`)

* Singular = the FHIR resource type: `EpisodeOfCare`.
* Plural = taken from the REST **path** in the catalog, because fhir-server already pluralises it
  properly: `/episodes-of-care` → split on `-` → capitalise each part → `EpisodesOfCare`.
* Two overrides exist where the plural would clash or be silly:
  `MedicationKnowledge → MedicationKnowledges`, `Media → MediaList`.

So `EpisodeOfCare` yields `getFhirEpisodeOfCare` and `searchFhirEpisodesOfCare`.

## The big problem: how do you create resolvers that are *different* per resource?

Strawberry normally reads a resolver's **parameters and return type** from its Python signature:

```python
@strawberry.field
def get_patient(self, id: str) -> PatientType: ...
```

But we have **one** piece of code that must act as 94 different resolvers, each with **different**
arguments (an Organization search has `name`, an Observation search has `code`, `date`, ...). We
can't write 94 signatures.

### The solution: `**kwargs` + a hand-made signature (`_signed`)

Each resolver is written once, taking `**kwargs`:

```python
async def read(self, info, **kwargs):
    ...
    kwargs["id"]
```

Then `_signed` **pastes on a custom signature** that lists exactly the arguments this resource has:

```python
def _signed(function, parameters, returns):
    resolver = translate_errors(function)            # wrap with error translation
    signature = [
        inspect.Parameter("self", POSITIONAL_OR_KEYWORD),
        inspect.Parameter("info", POSITIONAL_OR_KEYWORD, annotation=strawberry.types.Info),
        *parameters,                                 # the resource-specific arguments
    ]
    resolver.__signature__ = inspect.Signature(signature, return_annotation=returns)
    resolver.__annotations__ = {...}                 # keep annotations in step
    return resolver
```

Python lets you assign `__signature__` to any function; tools that inspect the function (like
Strawberry) believe it. So a function declared `(self, info, **kwargs)` *appears* to be
`(self, info, *, name: str | None = None, active: bool | None = None, ...)`. Strawberry builds
the GraphQL arguments from that fake signature, and at request time it calls the function with
those names as keyword arguments, which land in `kwargs`.

> **Analogy:** one actor (the function) wears a different name tag (the signature) for each play
> (resource). The audience (Strawberry) reads the name tag.

`keyword(name, annotation, default)` (in `search_args.py`) is a helper that makes one such
parameter.

## Closures: why each resource gets its own copy

Inside `_query_type(spec)` the resolvers `read`, `search`, ... are defined **inside** the function.
Each call to `_query_type` therefore creates **fresh** functions that "remember" that call's `spec`
(this is called a closure). So `read` for Patient remembers the Patient spec; `read` for
Observation remembers the Observation spec. Same code, different memory.

## Walkthrough: `_query_type(spec)`

```python
names   = names_for(spec)
extras  = EXTRAS.get(spec.key, ResourceExtras())     # special cases, usually empty
model   = getattr(fhir_resources, spec.resource_type)  # the Pydantic model, found by NAME
out     = output_type(model)                         # the GraphQL output type (chapter 03)
arguments = search_arguments(spec, model)            # typed search args (chapter 05)
result_type, build_result = _result_type(spec, names, extras, out)   # the search-result type
```

Note `getattr(fhir_resources, spec.resource_type)`: the catalog says `"Observation"`, and the
module `fhir_resources` has a class called `Observation`. That is how the two ingredients meet.

### The `read` resolver (get by id)

```python
async def read(self, info, **kwargs):
    actor      = require_gql_permission(info, permission_name(spec.key), "read")   # 1. may they?
    connector  = get_container(info).core.fhir_client()                            # 2. which backend?
    translator = translator_for(spec)                                              # 3. how does it talk?
    raw = await connector.get(translator.item_path(kwargs["id"]),
                              accept=translator.accept, actor=actor)               # 4. ask it
    return translator.from_wire(raw)                                               # 5. return FHIR JSON
```

The returned dict is read field-by-field by the readers from chapter 03.

### The `search` resolver

```python
async def run(info, kwargs, **result_params):
    filters = {"_id": kwargs.get("id"),
               "_lastUpdated": kwargs.get("last_updated"),
               **filter_values(arguments, kwargs)}        # every typed filter → FHIR name/value
    return await run_fhir_search(info, resource=..., translator=..., filters=filters,
                                 params=kwargs.get("params"), offset=..., sort=..., **result_params)

async def search(self, info, **kwargs):
    result = await run(info, kwargs, count=kwargs.get("count", 50), total=..., include=..., revinclude=...)
    return build_result(result)
```

`run_fhir_search` (in `app/gql/search.py`) does the actual work; see [05](05-search-arguments.md)
and [07](07-life-of-a-request.md).

### The search result type (`_result_type`)

A FHIR search returns a **Bundle** (a wrapper containing a list of entries plus paging info). We
reshape it into a friendly GraphQL object, `Fhir<Resource>SearchResult`, **also generated** at
start-up:

| Field | Meaning |
|-------|---------|
| `total` | number of matches across all pages (`null` with `total: NONE`) |
| `<plural>` e.g. `organizations` | the matches on this page, fully typed |
| `included<Plural>` | resources pulled in by `include`/`revinclude`, typed |
| `included` | the same, but raw JSON, for any resource type |
| `nextOffset` | where the next page starts, or `null` on the last page |
| `links` | the Bundle's `self`/`first`/`previous`/`next`/`last` links |
| `warnings` | e.g. "unknown search parameter was ignored" |

The code defines a dictionary `columns`: *attribute name → (GraphQL type, description, function that
extracts the value from the parsed search result)*. Then it builds a class from that dictionary, and
`build(searchset)` fills an instance by calling each extraction function. One table drives both the
type and the filling, so they cannot drift apart.

A resource may add extra columns through `extras.fields` (Location adds `distances`).

### The optional list query

Organization and Location also keep an older query `getFhirOrganizations(limit:)` returning
just the list (`extras.list_query`). It is the same search; it just returns `result.matches`.

### Assembling the fields

```python
fields = {
  f"get_fhir_{spec.key}": strawberry.field(
        resolver=_signed(read, [keyword("id", _ResourceId)], out),
        name=f"getFhir{names.singular}",
        description=...),
  f"search_fhir_{spec.key}": strawberry.field(
        resolver=_signed(search, [*filters, keyword("count", CountArg, 50), *paging,
                                  keyword("total", TotalArg, None),
                                  keyword("include", include_argument(spec, reverse=False), None),
                                  keyword("revinclude", include_argument(spec, reverse=True), None)],
                         result_type),
        name=f"searchFhir{names.plural}", ...),
}
...
return strawberry.type(type(f"Fhir{spec.resource_type}Query", (), fields),
                       description=f"Query fields for the {spec.resource_type} resource.")
```

The last line is the "manufacture a class from a dictionary" move: `type(name, bases, dict)`
creates a class whose attributes are those fields, and `strawberry.type(...)` turns it into a
GraphQL object type. That class is the **Query mixin** for this resource.

Every field also gets a **description** containing the permission needed
(`Requires the patient:read permission`), so the API documents itself.

## Walkthrough: `_mutation_type(spec)`

It builds the input types first:

```python
create_input = input_type(model)                                        # FhirPatientInput
patch_input  = input_type(patch_model, name=f"Fhir{spec.resource_type}PatchInput")
```

### create

```python
async def create(self, info, **kwargs):
    actor = require_gql_permission(info, permission_name(spec.key), "create")
    ...
    data = input_to_dict(kwargs["input"])        # GraphQL input → FHIR dict
    model.model_validate(data)                   # validate against the Pydantic model
    raw = await connector.post(translator.list_path(), translator.to_wire_create(data), ...)
    return translator.from_wire(raw)
```

Note the **validation**: before anything goes to the backend, the data is checked with the Pydantic
model. A failure raises `pydantic.ValidationError`, which the error layer turns into a GraphQL
error with code 422 ([07](07-life-of-a-request.md)).

### update

```python
data = patch_input_to_dict(kwargs["input"])      # keeps explicit nulls (= "clear this")
patch_model.model_validate(data)
raw = await connector.patch(translator.item_path(id), translator.to_wire_patch(data), ...)
```

`translator.to_wire_patch` is where backends differ: `internal` sends the dict as is, `medplum`
converts it to an RFC 6902 JSON Patch array ([08](08-connectors-and-translators.md)).

### delete

Calls `connector.delete(...)` and returns `True`.

### The permission names

Each operation checks `<resource>:<action>`:

| Operation | Permission |
|-----------|------------|
| get / search | `<key>:read` |
| create | `<key>:create` |
| update | `<key>:update` |
| delete | `<key>:delete` |
| link/unlink user | `<key>:link` |

`permission_name(key)` is the key except for one special case: the `list_resource` key checks the
permission named `list` (to match fhir-server).

### Append-only resources

`AuditEvent` cannot be updated or deleted on fhir-server (it answers 405). Offering mutations that
can only fail would be rude, so the builder simply **removes** them from the fields:

```python
if EXTRAS.get(spec.key, ResourceExtras()).append_only:
    fields.pop(f"update_fhir_{spec.key}")
    fields.pop(f"delete_fhir_{spec.key}")
```

They don't exist in the schema at all for that resource.

## Why this design is good

* **Fix once, fixed everywhere.** A bug or improvement in `read` applies to all 94 resources.
* **No drift.** Types come from the models, arguments from the catalog; both are regenerated from
  the backend.
* **No resource names in the builder.** The builder never says `if resource == "Patient"`. Special
  cases live in `extras.py` ([09](09-extras-and-special-cases.md)).

Next: [05 – Search arguments](05-search-arguments.md)
