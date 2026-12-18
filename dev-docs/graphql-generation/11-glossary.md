# 11 – Glossary (every strange word, explained simply)

**Actor** – the logged-in person making the request, as an `AuthUser` object (their id, organisation
and token).

**Argument** – an input to a GraphQL field, like `id` in `getFhirPatient(id: "7")`.

**Backend** – the real system that stores the data (fhir-server, Medplum, Epic, ...).

**Backbone element** – a nested sub-form that belongs to just one resource, e.g.
`OrganizationContact`.

**Builder** – the code in `app/gql/resource/builder.py` that manufactures one resource's queries and
mutations from its catalog entry.

**Bundle** – FHIR's "envelope" holding a list of resources. A search returns a *searchset* Bundle.

**Catalog** – `app/schemas/resource_catalog.py`: one entry per resource with its name, URL path,
search filters and includes. Generated.

**Closure** – a function that remembers the variables of the place it was created. It's why one
`read` function can behave as "Patient's read" and another as "Observation's read".

**Connector** – the code that talks to one backend (URL, HTTP, login).

**Context** – a small object created for each request, handed to every resolver as `info.context`.

**DI container** – "dependency injection": a box (`app/di/`) that creates and shares long-lived objects
like the connector.

**Escape hatch (`params`)** – the generic list of `{name, value}` search pairs that lets a client send
any FHIR search parameter even if it has no typed argument.

**FHIR** – "Fast Healthcare Interoperability Resources", the standard for health data. R4 is version 4.

**Field** – one item in a GraphQL type (`name` in `FhirPatientType`), or one entry in Query/Mutation
(`getFhirPatient`).

**Generated file** – written by a script; never edited by hand.

**GraphiQL** – the in-browser playground for trying queries. Off in production.

**GraphQL** – a way to ask an API for exactly the fields you want, through one URL, against a typed
schema.

**Include / revinclude** – FHIR search options to also return resources that your matches point to
(`include`) or that point at your matches (`revinclude`).

**Input type** – a GraphQL type used for arguments (`FhirPatientInput`). Different from an output type.

**JSON Patch (RFC 6902)** – a list of edit steps (`add`, `remove`, ...). Medplum's way to update.

**JSON Merge Patch (RFC 7386)** – "send the pieces you want changed; `null` means delete". The
gateway's update model; `internal` takes it as is.

**JWT** – JSON Web Token: a signed login token that carries who you are and your permissions.

**Key** – a resource's snake_case name (`episode_of_care`) used for permissions and `routes.enabled`.

**Mixin** – a small class whose fields get mixed into a bigger class by inheritance (each resource's
Query/Mutation piece into the root `Query`/`Mutation`).

**Models** – the Pydantic classes describing each FHIR resource and datatype.

**Mutation** – a GraphQL operation that changes data (create/update/delete).

**OperationOutcome** – FHIR's standard error/warning report resource.

**Output type** – a GraphQL type used for answers (`FhirPatientType`).

**Patch model** – e.g. `OrganizationPatch`: the resource model with every top-level field optional, used
for updates.

**Permission** – a string `resource:action`, e.g. `patient:read`, kept in the JWT.

**Protocol** – a Python "anything with these methods counts" interface (`Connector`,
`ResourceWireTranslator`).

**Pydantic** – a Python library that describes data shapes with type hints and validates data.

**Query** – a GraphQL operation that only reads.

**RBAC** – Role-Based Access Control: checking whether the caller has the needed permission.

**Reader** – the tiny generated function behind each output field that does `dict.get("fhirName")`.

**Resolver** – the function that produces the value of a GraphQL field.

**Resource** – one kind of FHIR record (Patient, Observation, ...). 94 are exposed.

**Resource key / resource type** – `episode_of_care` (key) vs `EpisodeOfCare` (type).

**Result type** – `Fhir<Resource>SearchResult`: the generated GraphQL shape of a search answer.

**Scalar** – a basic GraphQL value: `String`, `Int`, `Float`, `Boolean`, plus `JSON` here for "any
JSON".

**Schema** – the complete menu of everything the GraphQL API offers. Built in memory at start-up.

**Searchset** – a Bundle of search results; also our parsed `Searchset` object.

**Selector** – the DI object that chooses which connector to use from config.

**Signature (`__signature__`)** – the list of a function's parameters. We give generic functions a
custom one so Strawberry publishes the right arguments.

**Strawberry** – the Python GraphQL library used here.

**Sync (`sync_schemas.py`)** – the script that copies models and regenerates the catalog from
fhir-server.

**Translator** – the per-backend, per-resource "interpreter": paths, patch format, search parameters.

**UNSET** – Strawberry's marker for "the client did not send this field" (different from `null`).

**`type(name, bases, dict)`** – Python's way to create a class while the program runs. Used all
over the generator.

**Wire** – what is actually sent over the network. "Wire format" = the real JSON/URLs sent to the
backend.

Back to the [index](README.md).
