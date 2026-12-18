# 03 – Turning Pydantic models into GraphQL types

File: `app/gql/fhir_types.py`

This is the part that creates the **shapes of data** in the schema: `FhirPatientType`,
`FhirHumanNameType`, `FhirCodingInput`, and so on.

## The goal

Input: a Pydantic model, e.g. `Organization`.
Output: a Strawberry GraphQL type with the same fields.

```
  Pydantic model Organization            GraphQL
  ─────────────────────────              ──────────────────────────────
  name: String | None              ──►   type FhirOrganizationType { name: String  ... }
  address: list[Address] | None    ──►                               address: [FhirAddressType!]
  partOf: Reference | None         ──►                               partOf: FhirReferenceType
```

The module offers two public functions:

```python
output_type(Organization)   # → FhirOrganizationType   (used for answers)
input_type(Organization)    # → FhirOrganizationInput  (used for create/update arguments)
```

## Why two families?

GraphQL has a rule: a type used for **output** cannot be used for **input**. They must be different
classes, even when they describe the same thing. So we keep two builders:

```python
_OUTPUT = _Builder(is_input=False)    # makes  Fhir…Type   (strawberry.type)
_INPUT  = _Builder(is_input=True)     # makes  Fhir…Input  (strawberry.input)
```

Both builders are **shared by every resource**. That is important: `Coding` is used by almost every
resource, but it is built **once** and becomes a single `FhirCodingType`. Each builder remembers
what it already made in `self.classes` (a dictionary: model → generated class).

## Step by step: `_Builder.build(model)`

It works in **two passes**. Why two? Because FHIR types point to each other, even in circles
(`Questionnaire.item` contains `Questionnaire.item`). To write the field `item: [QuestionnaireItem]`
the class `QuestionnaireItem` must already exist – but it may not be finished yet.

The solution is like building a town: **first lay down empty plots with addresses, then build the
houses.**

### Pass 1 – `_discover`: make empty classes

```python
cls = type(type_name, (), {"__module__": __name__})   # an EMPTY class with a name
self.classes[current] = cls
```

It starts at the requested model and **follows every field** (through lists, optionals and
unions, using `_models_in`) to find every other model reachable from it. For each new model it
creates an empty class, named `Fhir<ModelName><Type|Input>`. A to-do list (`todo`) is used instead
of recursion, and models already in `self.classes` are skipped, so cycles do not loop forever.

### Pass 2 – `_decorate`: fill in the fields

For each new empty class, for each Pydantic field it:

1. **Skips** server-managed fields on *inputs* of a resource: `id` and `meta` (the server assigns
   them; clients can't set them).
2. Finds the **FHIR name**. Some FHIR names are Python keywords (`class`, `from`), so the Pydantic
   field is `class_` with an alias `class`. We use `info.alias or attr` so GraphQL shows the real
   name `class`.
3. Translates the annotation with `_gql_type` (table below).
4. Decides **nullability**:
   * **Output** fields are *always nullable*. A backend may legitimately not have a field, and
     other EHRs may omit even "required" ones. A missing field must be `null`, not crash the query.
   * **Input** fields are non-null only if the model says the field is required (FHIR `1..1`/`1..*`).
5. Attaches a Strawberry field carrying the FHIR name and **HL7's own description**.
6. Calls `strawberry.type(cls, ...)` or `strawberry.input(cls, ...)` – the moment it becomes a real
   GraphQL type.

### The translation table (`_gql_type`)

| Pydantic annotation | GraphQL |
|--------------------|---------|
| `str`, `int`, `float`, `bool` | `String`, `Int`, `Float`, `Boolean` |
| `X \| None` / `Optional[X]` | unwrapped (nullability is decided separately, see above) |
| a union of several real types | `JSON` (we can't express it, so we allow anything) |
| `list[X]` | `[X]` |
| `Literal["a","b"]` (a code list) | `String` (the allowed codes are in the description) |
| `Annotated[X, constraints]` | `X` (constraints are validation's job, not GraphQL's) |
| a bare `dict` (e.g. `contained`, extension values) | `JSON` scalar |
| another Pydantic model | **that model's own GraphQL type** (`self.classes[...]`) |

## Reading data: output fields use a "reader"

This is the neat trick that makes reads simple and tolerant.

The backend returns plain **FHIR JSON** (a Python `dict`). We do **not** convert it into a Pydantic
object first. Instead every generated output field gets a tiny resolver:

```python
def _reader(attr, fhir_name, annotation):
    def read(root):
        if isinstance(root, dict):
            return root.get(fhir_name)      # look the element up in the raw JSON
        return getattr(root, attr, None)    # (also works for a Pydantic object)
    read.__annotations__["return"] = annotation
    return read
```

So if the backend sends

```json
{"resourceType": "Organization", "id": "7", "name": "Acme Clinic"}
```

and the client asked for `{ id name address { city } }`:

* `id` → `root.get("id")` → `"7"`
* `name` → `"Acme Clinic"`
* `address` → `root.get("address")` → `None` → `null`

Nothing is validated on the way out, **on purpose**. The gateway fronts other systems (Epic,
OpenEMR...) whose records may break an R4 rule; one missing field must not fail the whole query.

The `read.__annotations__["return"] = annotation` line is needed because Strawberry learns the
GraphQL type of a resolver from its **return annotation**.

## Writing data: `input_to_dict`

For `create` and `update`, the client sends a GraphQL **input object**. The backend wants FHIR JSON.
`input_to_dict(value)` converts back:

```python
for field in dataclasses.fields(value):
    item = getattr(value, field.name)
    if item is strawberry.UNSET or item is None:
        continue                                   # leave out what wasn't supplied
    out[names.get(field.name, field.name)] = input_to_dict(item)   # FHIR name as the key
```

* Keys are put back to the **FHIR element names** (using `self.fhir_names`, a map remembered while
  decorating: e.g. `class_` → `class`).
* Fields not supplied are omitted.
* It recurses into nested objects and lists.

### The UNSET trick (why updates can "clear" things)

Optional input fields default to `strawberry.UNSET`, **not** `None`:

```python
if not required:
    kwargs["default"] = strawberry.UNSET
```

That lets us tell apart two things the client may mean:

| Client sends | Python sees | Meaning for an update |
|-------------|-------------|----------------------|
| (field left out) | `UNSET` | "leave this element alone" |
| `partOf: null` | `None` | "**remove** this element" |

`input_to_dict` drops both (right for *creating*). `patch_input_to_dict` drops only `UNSET` and
**keeps `None`** at the top level (right for *updating*, following the JSON Merge Patch standard,
RFC 7386). Only the top level matters: if you supply an element, it replaces the stored one as a
whole.

## The Patch model

For update the builder uses `OrganizationPatch` (the model whose every top-level field is optional)
and names its input type explicitly:

```python
patch_input = input_type(patch_model, name="FhirOrganizationPatchInput")
```

Same nested types as create (a `Coding` is still `FhirCodingInput`), but the top level is "all
optional", which is what a partial update needs.

## What you can see in GraphiQL

```graphql
type FhirOrganizationType {
  """The logical id of the resource ... Server-managed ..."""
  id: String
  name: String
  address: [FhirAddressType!]
  partOf: FhirReferenceType
  ...
}
```

Descriptions come straight from the Pydantic `Field(description=...)`, which comes from HL7.

## Summary

* Pass 1 plants empty classes, pass 2 fills them – so circular types work.
* One builder per family, shared by all resources → each datatype exists **once**.
* Outputs read straight from the backend's JSON; they never fail on missing data.
* Inputs convert back to FHIR JSON with `input_to_dict` / `patch_input_to_dict`, and are validated
  with the Pydantic model before being sent.

Next: [04 – Building one resource](04-building-one-resource.md)
