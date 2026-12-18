# 05 – Search arguments

Files: `app/gql/resource/search_args.py` and `app/gql/search.py`

Searching is the most complicated operation, so it gets its own chapter.

## First: what is a FHIR search?

In FHIR you search with a URL query string:

```
GET /organizations?name=acme&address-city=Paris&_count=10&_sort=-_lastUpdated
```

* `name`, `address-city` are **search parameters** (filters) specific to Organization.
* `_count`, `_sort`, `_offset`, `_total`, `_include` are **result parameters** common to all resources.
* The value has its own mini-language: `a,b` means "a OR b"; `system|code` for codes;
  `ge2024-01-01` for "on or after this date"; repeating a parameter means AND.

Our GraphQL has to let clients use all of that.

## The design: typed arguments for known filters + one escape hatch

Every FHIR search parameter in the catalog becomes **its own GraphQL argument**:

```graphql
searchFhirOrganizations(
  name: String
  addressCity: String
  partof: String
  active: Boolean
  ...
  params: [FhirSearchParamInput!]   # the escape hatch
  count: Int = 50
  offset: Int = 0
  sort: String
  total: FhirSearchTotal
  include: [String!]
  revinclude: [String!]
)
```

* **Typed arguments** are great for tools and humans: autocompletion shows every filter, each with
  documentation.
* **`params`** is the **escape hatch**: a list of `{name, value}` pairs sent to the backend
  **verbatim**. This reaches things that can't each be an argument: modifiers (`name:exact`,
  `name:contains`), chains (`partof.name`), `_summary`, `_elements`, a second occurrence of a
  parameter to AND it, etc.

```graphql
searchFhirOrganizations(name: "acme", params: [{name: "name:exact", value: "Acme Clinic"}])
```

## Step 1 – argument names: `graphql_name`

FHIR names use dashes (`address-city`). GraphQL names are camelCase:

```python
def graphql_name(fhir_name):
    head, *rest = fhir_name.replace("_", "-").split("-")
    return head + "".join(part[:1].upper() + part[1:] for part in rest)
```

| FHIR | GraphQL |
|------|---------|
| `address-city` | `addressCity` |
| `general-practitioner` | `generalPractitioner` |
| `name` | `name` |

One legacy override exists: `address-postalcode → addressPostalCode` (kept so early callers don't
break).

## Step 2 – argument types: `search_arguments`

For each `SearchParamSpec` in the catalog it creates a `SearchArgument` containing:

| Field | Example | Why |
|-------|---------|-----|
| `fhir_name` | `address-city` | what is sent to the backend |
| `gql_name` | `addressCity` | what the client types |
| `python_name` | `p_addressCity` | the keyword inside the resolver |
| `parameter` | an `inspect.Parameter` | what `_signed` pastes into the fake signature |

`python_name` has the prefix `p_` because a FHIR name might be a Python keyword (`class`, `for`) or
shadow a built-in (`type`, `id`); with the prefix it is always a legal variable name.

The value type is `String` for everything, because FHIR's value syntax is text. **One exception:**
`active` becomes `Boolean` when the resource's `active` field is really a boolean (`_is_boolean`
looks through the `Annotated[...]` / `Optional` wrappers to check). Booleans are converted back to
the lower-case text `true`/`false` in `filter_values`.

## Step 3 – argument documentation: `_description`

The description is **assembled** so that a person (or an AI tool) reading the schema knows how to
use the filter:

```
Organization `address-city`: A city specified in an address. FHIR string search: matches when the
field equals or starts with the value, ignoring case and accents. Comma-separated values are OR'd.
Example: `Paris`.
```

It is built from: resource name + parameter name + the description from the catalog + a **syntax
help** that depends on the parameter *type* (`_TYPE_DOCS`: string/token/reference/date/number/
quantity/uri/composite) + the allowed reference targets (`Targets: Organization.`) + the example.

## Step 4 – include / revinclude

`include_argument(spec, reverse)` builds the `include` and `revinclude` arguments. Its description
lists the exact values fhir-server supports for *this* resource (taken from the catalog's
`includes`/`revincludes`), e.g. ``Supported on fhir-server: `Location:organization` ``.

* `_include` = "also give me the things my matches **point to**" (a Location's Organization).
* `_revinclude` = "also give me things that **point at** my matches".

## Step 5 – the shared arguments (`app/gql/search.py`)

The parameters that mean the same on every resource are declared **once**, in `search.py`, and
reused: `IdArg` (`_id`), `LastUpdatedArg`, `ParamsArg`, `CountArg`, `OffsetArg`, `SortArg`,
`TotalArg`. They are `Annotated[...]` aliases carrying the description:

```python
CountArg = Annotated[int, strawberry.argument(description="Page size — FHIR `_count` (default 50).")]
```

Also in `search.py`:

* `FhirSearchParamInput` – the `{name, value}` input type.
* `FhirSearchTotal` – an enum `ACCURATE | ESTIMATE | NONE`, whose values are the exact text sent as
  `_total`.
* `FhirBundleLinkType` – `{relation, url}`.

The builder puts them together:

```python
filters = [keyword("id", IdArg, None),
           keyword("last_updated", LastUpdatedArg, None),
           *(a.parameter for a in arguments),      # the per-resource typed filters
           keyword("params", ParamsArg, None)]
paging  = [keyword("offset", OffsetArg, 0), keyword("sort", SortArg, None)]
```

## Step 6 – from arguments to a backend URL

At request time (see also [07](07-life-of-a-request.md)):

1. **`filter_values`** turns the resolver's keyword arguments into `{fhir_name: text}`:
   `{"address-city": "Paris", "name": None, ...}`.
2. **`run`** (in the builder) adds `_id` and `_lastUpdated`.
3. **`run_fhir_search`** calls `translator.search_params(...)`, which calls
   **`build_search_params`** (`app/connectors/fhir_search.py`). It builds
   `{name: [value, ...]}` – a *list* per name because repeating a key means AND – in this order:
   * typed filters (skipping `None`/empty),
   * the `params` pairs (verbatim),
   * `_count`, `_offset`, `_sort`, `_total`, `_include`, `_revinclude`.
4. httpx turns it into `?name=acme&address-city=Paris&_count=50&_offset=0`.

## Step 7 – from the backend's answer back to GraphQL

The backend replies with a searchset **Bundle**:

```json
{"resourceType":"Bundle","total":2,
 "link":[{"relation":"self","url":"..."},{"relation":"next","url":"...?_offset=50"}],
 "entry":[
   {"resource":{...Organization...},"search":{"mode":"match"}},
   {"resource":{...Location...},    "search":{"mode":"include"}},
   {"resource":{"resourceType":"OperationOutcome","issue":[{"diagnostics":"unknown parameter x ignored"}]},
    "search":{"mode":"outcome"}}
 ]}
```

`parse_searchset` splits it into a `Searchset` object:

| Entry's `search.mode` | Goes to |
|----------------------|---------|
| `match` (or missing) | `matches` |
| `include` | `included` |
| `outcome` / an `OperationOutcome` | `warnings` (each issue's text) |

It also reads `total`, collects the `links`, and parses the `_offset` out of the `next` link to fill
`next_offset`, so a client can page with `offset: nextOffset` without parsing URLs.

Then the result type from [04](04-building-one-resource.md) is filled from this object.

## Example round trip

```graphql
query {
  searchFhirOrganizations(name: "acme", count: 2, total: ACCURATE) {
    total
    nextOffset
    organizations { id name }
    warnings
  }
}
```

becomes `GET /organizations?name=acme&_count=2&_offset=0&_total=accurate` and returns e.g.

```json
{"data":{"searchFhirOrganizations":{"total":5,"nextOffset":2,
  "organizations":[{"id":"7","name":"Acme Clinic"},{"id":"9","name":"Acme Labs"}],"warnings":[]}}}
```

Next: [06 – Composing the schema](06-composing-the-schema.md)
