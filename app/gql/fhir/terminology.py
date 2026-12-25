"""
GraphQL queries for fhir-server's terminology service (`/api/v1/terminology`).

Terminology is not a FHIR resource: it has no create / update / delete and no catalog entry, so
it is not built by app.gql.fhir.resource. It is a separate, read-only part of the schema that is
switched on by listing `terminology` in `configs/config.yaml`'s `routes.enabled` (the same
switch fhir-server uses for its own terminology router).

Every query forwards the caller's bearer token to fhir-server, which verifies it on every route
(there is no permission scope of its own yet, so any authenticated caller may read terminology).
The gateway only reshapes the JSON into typed GraphQL fields: the service decides what matches.

Queries:
  searchTerminologyConcepts      full-text search across every loaded code system
  terminologyConceptsForField    the concepts a resource field's value-set binding allows
  lookupTerminologyConcept       one concept by system + code (found=false, not an error, if absent)
  lookupTerminologyConcepts      the same for many codes in one round trip
  validateTerminologyCode        is this code valid for resource.field, given the binding strength
  translateTerminologyConcept    the stored mappings of a code into another code system
  terminologyCodeSystems         every loaded code system
  terminologyValueSets           value sets, optionally filtered
  expandTerminologyValueSet      the concepts of one value set, by its numeric id
  expandTerminologyValueSetByUrl the same, by canonical URL (no id lookup first), with definitions
  validateCodeInValueSet         is this code a member of the value set with this canonical URL
"""

from typing import Annotated, Any

import strawberry

from app.gql.context import get_container
from app.gql.errors import translate_errors

# -- output types ---------------------------------------------------------------------------------


@strawberry.type(description="One terminology concept (a code in a code system).")
class TerminologyConcept:
    """A concept as fhir-server stores it."""

    id: int = strawberry.field(description="fhir-server's internal concept id.")
    code: str = strawberry.field(description="The code, e.g. `E11`.")
    display: str = strawberry.field(description="The human-readable name of the code.")
    definition: str | None = strawberry.field(
        default=None, description="The code system's definition, when it has one."
    )
    synonyms: list[str] = strawberry.field(
        default_factory=list,
        description="Other names of the code (e.g. `sugar test`), in the order they were stored. A concept that came with synonyms of its own (every SNOMED CT concept) lists those first, then the ones a clinic list added. Empty when it has none.",
    )
    active: bool = strawberry.field(
        default=True, description="False when the code system has retired the code."
    )
    system: str = strawberry.field(
        default="", description="Canonical URL of the code system the code belongs to."
    )
    system_name: str = strawberry.field(
        default="", description="Short name of the code system, e.g. `ICD-10-CM`."
    )


@strawberry.type(description="A code system loaded into the terminology service.")
class TerminologyCodeSystem:
    """A loaded code system."""

    id: int = strawberry.field(description="fhir-server's internal code system id.")
    canonical_url: str = strawberry.field(description="Canonical URL, e.g. http://snomed.info/sct.")
    name: str = strawberry.field(description="Machine-friendly name.")
    title: str | None = strawberry.field(default=None, description="Human title.")
    version: str | None = strawberry.field(default=None, description="Code system version.")
    publisher: str | None = strawberry.field(default=None, description="Publisher.")
    content_mode: str | None = strawberry.field(
        default=None, description="FHIR content mode: complete, fragment, ..."
    )
    active: bool = strawberry.field(default=True, description="Whether the system is in use.")


@strawberry.type(description="A value set: the codes a FHIR element is bound to.")
class TerminologyValueSet:
    """A value set."""

    id: int = strawberry.field(description="fhir-server's internal value set id.")
    canonical_url: str = strawberry.field(description="Canonical URL of the value set.")
    name: str = strawberry.field(description="Machine-friendly name.")
    title: str | None = strawberry.field(default=None, description="Human title.")
    description: str | None = strawberry.field(default=None, description="What it contains.")
    version: str | None = strawberry.field(default=None, description="Value set version.")
    binding_strength: str = strawberry.field(
        default="", description="required | extensible | preferred | example."
    )
    active: bool = strawberry.field(default=True, description="Whether the set is in use.")


@strawberry.type(description="A page of concepts matching a text search.")
class TerminologyConceptSearchResult:
    """Result of `searchTerminologyConcepts`."""

    total: int = strawberry.field(description="Matches across all pages.")
    limit: int = strawberry.field(description="Page size used.")
    offset: int = strawberry.field(description="Records skipped.")
    concepts: list[TerminologyConcept] = strawberry.field(description="This page, best match first.")


@strawberry.type(description="The concepts allowed for one resource field.")
class TerminologyFieldConcepts:
    """Result of `terminologyConceptsForField`."""

    resource: str = strawberry.field(description="The FHIR resource type asked about.")
    field: str = strawberry.field(description="The field asked about.")
    value_set: TerminologyValueSet | None = strawberry.field(
        default=None, description="The bound value set; null when the field has no binding."
    )
    binding_strength: str | None = strawberry.field(
        default=None, description="required | extensible | preferred | example."
    )
    multiple_allowed: bool = strawberry.field(
        default=False, description="Whether the field may hold more than one code."
    )
    total: int = strawberry.field(default=0, description="Concepts across all pages.")
    limit: int = strawberry.field(default=0, description="Page size used.")
    offset: int = strawberry.field(default=0, description="Records skipped.")
    concepts: list[TerminologyConcept] = strawberry.field(
        default_factory=list, description="This page of allowed concepts."
    )


@strawberry.type(description="The outcome of looking up one code.")
class TerminologyLookupResult:
    """Result of one lookup."""

    found: bool = strawberry.field(description="False when the code does not exist.")
    concept: TerminologyConcept | None = strawberry.field(
        default=None, description="The concept, when found."
    )
    code_system: TerminologyCodeSystem | None = strawberry.field(
        default=None, description="Its code system, when found."
    )


@strawberry.type(description="Whether a code is acceptable for a resource field.")
class TerminologyValidation:
    """Result of `validateTerminologyCode`."""

    valid: bool = strawberry.field(description="Whether the code may be used.")
    in_value_set: bool = strawberry.field(description="Whether the code is in the bound value set.")
    binding_strength: str | None = strawberry.field(
        default=None,
        description=(
            "required | extensible | preferred | example. A code outside a `required` set is "
            "invalid; outside an extensible or preferred one it is valid with a warning."
        ),
    )
    concept: TerminologyConcept | None = strawberry.field(
        default=None, description="The concept, when the code exists."
    )
    value_set: TerminologyValueSet | None = strawberry.field(
        default=None, description="The value set it was checked against."
    )
    message: str = strawberry.field(default="", description="Why, in words.")


@strawberry.type(description="One mapping of a source code to a target-system code.")
class TerminologyTranslation:
    """One translation."""

    concept: TerminologyConcept = strawberry.field(description="The target concept.")
    equivalence: str = strawberry.field(
        description="FHIR ConceptMap equivalence: equivalent, wider, narrower, ..."
    )
    confidence: float | None = strawberry.field(
        default=None, description="Mapping confidence, 0 to 1, when recorded."
    )


@strawberry.type(description="The stored translations of a code into another system.")
class TerminologyTranslationResult:
    """Result of `translateTerminologyConcept`."""

    found: bool = strawberry.field(description="Whether the source code exists.")
    source_system: str = strawberry.field(description="The source code system asked about.")
    source_code: str = strawberry.field(description="The source code asked about.")
    target_system: str = strawberry.field(description="The target code system asked about.")
    source_concept: TerminologyConcept | None = strawberry.field(
        default=None, description="The source concept, when found."
    )
    translations: list[TerminologyTranslation] = strawberry.field(
        default_factory=list, description="Every stored mapping; empty when none."
    )


@strawberry.type(description="A page of value sets.")
class TerminologyValueSetList:
    """Result of `terminologyValueSets`."""

    total: int = strawberry.field(description="Value sets across all pages.")
    limit: int = strawberry.field(description="Page size used.")
    offset: int = strawberry.field(description="Records skipped.")
    value_sets: list[TerminologyValueSet] = strawberry.field(description="This page.")


@strawberry.type(description="The concepts of one value set.")
class TerminologyValueSetExpansion:
    """Result of `expandTerminologyValueSet`."""

    value_set: TerminologyValueSet = strawberry.field(description="The value set expanded.")
    total: int = strawberry.field(description="Concepts across all pages.")
    limit: int = strawberry.field(description="Page size used.")
    offset: int = strawberry.field(description="Records skipped.")
    concepts: list[TerminologyConcept] = strawberry.field(description="This page.")


@strawberry.type(description="The concepts of one value set, found by its canonical URL.")
class TerminologyUrlExpansion:
    """Result of `expandTerminologyValueSetByUrl`."""

    url: str = strawberry.field(description="Canonical URL of the value set.")
    name: str | None = strawberry.field(default=None, description="Machine-friendly name.")
    title: str | None = strawberry.field(default=None, description="Human title.")
    version: str | None = strawberry.field(default=None, description="Value set version.")
    total: int = strawberry.field(description="Concepts across all pages.")
    limit: int = strawberry.field(description="Page size used.")
    offset: int = strawberry.field(description="Records skipped.")
    concepts: list[TerminologyConcept] = strawberry.field(
        description="This page. Each has its definition and synonyms when the terminology service stores them."
    )


@strawberry.type(description="Whether a code is a member of a value set (FHIR $validate-code).")
class ValueSetCodeValidation:
    """Result of `validateCodeInValueSet`."""

    result: bool = strawberry.field(description="True when the code is in the value set.")
    message: str = strawberry.field(default="", description="Why, in words.")
    display: str | None = strawberry.field(
        default=None, description="The code's display text, when it exists."
    )


@strawberry.input(description="A system + code pair to look up.")
class TerminologyCodeInput:
    """One item of a batch lookup."""

    system: str = strawberry.field(description="Canonical URL of the code system.")
    code: str = strawberry.field(description="The code.")


# -- JSON -> typed objects -------------------------------------------------------------------------


def _concept(raw: dict | None) -> TerminologyConcept | None:
    """A ConceptResponse dict as a TerminologyConcept (None stays None)."""
    if raw is None:
        return None
    return TerminologyConcept(
        id=raw["id"],
        code=raw["code"],
        display=raw["display"],
        definition=raw.get("definition"),
        synonyms=list(raw.get("synonyms") or []),
        active=raw.get("active", True),
        system=raw.get("system", ""),
        system_name=raw.get("system_name", ""),
    )


def _code_system(raw: dict | None) -> TerminologyCodeSystem | None:
    """A CodeSystemResponse dict as a TerminologyCodeSystem."""
    if raw is None:
        return None
    return TerminologyCodeSystem(
        id=raw["id"],
        canonical_url=raw["canonical_url"],
        name=raw["name"],
        title=raw.get("title"),
        version=raw.get("version"),
        publisher=raw.get("publisher"),
        content_mode=raw.get("content_mode"),
        active=raw.get("active", True),
    )


def _value_set(raw: dict | None) -> TerminologyValueSet | None:
    """A ValueSetResponse dict as a TerminologyValueSet."""
    if raw is None:
        return None
    return TerminologyValueSet(
        id=raw["id"],
        canonical_url=raw["canonical_url"],
        name=raw["name"],
        title=raw.get("title"),
        description=raw.get("description"),
        version=raw.get("version"),
        binding_strength=raw.get("binding_strength", ""),
        active=raw.get("active", True),
    )


def _concepts(raws: list[dict] | None) -> list[TerminologyConcept]:
    """A list of ConceptResponse dicts."""
    return [_concept(c) for c in raws or []]


def _lookup(raw: dict) -> TerminologyLookupResult:
    """A LookupResult dict."""
    return TerminologyLookupResult(
        found=raw["found"],
        concept=_concept(raw.get("concept")),
        code_system=_code_system(raw.get("code_system")),
    )


# -- resolvers ---------------------------------------------------------------------------------------


def _call(info: strawberry.types.Info) -> tuple[Any, str | None]:
    """The shared terminology client and the caller's bearer token (forwarded to fhir-server)."""
    client = get_container(info).core.terminology_client()
    return client, getattr(info.context.request.state, "token", None)


_Limit = Annotated[int, strawberry.argument(description="Page size.")]
_Offset = Annotated[int, strawberry.argument(description="Records to skip.")]


@strawberry.type(description="Read-only queries over the terminology service.")
class TerminologyQuery:
    """Mixin composed into the root Query when `terminology` is in `routes.enabled`."""

    @strawberry.field(
        name="searchTerminologyConcepts",
        description=(
            "Full-text search across the concept display names of every loaded code system, "
            "best match first. Optionally limited to one code system."
        ),
    )
    @translate_errors
    async def search_terminology_concepts(
        self,
        info: strawberry.types.Info,
        q: Annotated[str, strawberry.argument(description="Text to find, e.g. `diabetes`.")],
        system: Annotated[
            str | None,
            strawberry.argument(description="Only this code system (canonical URL)."),
        ] = None,
        limit: _Limit = 20,
        offset: _Offset = 0,
    ) -> TerminologyConceptSearchResult:
        client, token = _call(info)
        raw = await client.search(q, system, limit, offset, token=token)
        return TerminologyConceptSearchResult(
            total=raw["total"],
            limit=raw["limit"],
            offset=raw["offset"],
            concepts=_concepts(raw.get("data")),
        )

    @strawberry.field(
        name="terminologyConceptsForField",
        description=(
            "The concepts a FHIR resource field is bound to, e.g. resource `Condition`, field "
            "`clinicalStatus`: what to offer in a dropdown. Optional text filter within the set."
        ),
    )
    @translate_errors
    async def terminology_concepts_for_field(
        self,
        info: strawberry.types.Info,
        resource: Annotated[str, strawberry.argument(description="FHIR resource type.")],
        field: Annotated[str, strawberry.argument(description="Field name on that resource.")],
        q: Annotated[
            str | None, strawberry.argument(description="Text filter within the value set.")
        ] = None,
        limit: _Limit = 50,
        offset: _Offset = 0,
    ) -> TerminologyFieldConcepts:
        client, token = _call(info)
        raw = await client.get_concepts_for_field(
            resource, field, q, limit, offset, token=token
        )
        return TerminologyFieldConcepts(
            resource=raw["resource"],
            field=raw["field"],
            value_set=_value_set(raw.get("value_set")),
            binding_strength=raw.get("binding_strength"),
            multiple_allowed=raw.get("multiple_allowed", False),
            total=raw["total"],
            limit=raw["limit"],
            offset=raw["offset"],
            concepts=_concepts(raw.get("concepts")),
        )

    @strawberry.field(
        name="lookupTerminologyConcept",
        description=(
            "One concept by code system URL and code. A code that does not exist is "
            "`found: false`, not an error."
        ),
    )
    @translate_errors
    async def lookup_terminology_concept(
        self,
        info: strawberry.types.Info,
        system: Annotated[str, strawberry.argument(description="Code system canonical URL.")],
        code: Annotated[str, strawberry.argument(description="The code.")],
    ) -> TerminologyLookupResult:
        client, token = _call(info)
        return _lookup(await client.lookup(system, code, token=token))

    @strawberry.field(
        name="lookupTerminologyConcepts",
        description="Look up many codes in one request; each item is found or not on its own.",
    )
    @translate_errors
    async def lookup_terminology_concepts(
        self,
        info: strawberry.types.Info,
        items: Annotated[
            list[TerminologyCodeInput], strawberry.argument(description="The codes to look up.")
        ],
    ) -> list[TerminologyLookupResult]:
        client, token = _call(info)
        raw = await client.lookup_batch(
            [{"system": i.system, "code": i.code} for i in items], token=token
        )
        return [_lookup(r) for r in raw["results"]]

    @strawberry.field(
        name="validateTerminologyCode",
        description=(
            "Whether a code may be used in a resource field, by the field's value-set binding: "
            "outside a `required` set it is invalid; outside an extensible or preferred set it "
            "is valid with a warning in `message`."
        ),
    )
    @translate_errors
    async def validate_terminology_code(
        self,
        info: strawberry.types.Info,
        resource: Annotated[str, strawberry.argument(description="FHIR resource type.")],
        field: Annotated[str, strawberry.argument(description="Field name on that resource.")],
        system: Annotated[str, strawberry.argument(description="Code system canonical URL.")],
        code: Annotated[str, strawberry.argument(description="The code to check.")],
    ) -> TerminologyValidation:
        client, token = _call(info)
        raw = await client.validate(resource, field, system, code, token=token)
        return TerminologyValidation(
            valid=raw["valid"],
            in_value_set=raw["in_value_set"],
            binding_strength=raw.get("binding_strength"),
            concept=_concept(raw.get("concept")),
            value_set=_value_set(raw.get("value_set")),
            message=raw.get("message", ""),
        )

    @strawberry.field(
        name="translateTerminologyConcept",
        description=(
            "The mappings stored for a code into another code system (e.g. ICD-10-CM to "
            "SNOMED CT). Only stored mappings are returned; none are computed."
        ),
    )
    @translate_errors
    async def translate_terminology_concept(
        self,
        info: strawberry.types.Info,
        system: Annotated[str, strawberry.argument(description="Source code system URL.")],
        code: Annotated[str, strawberry.argument(description="Source code.")],
        target_system: Annotated[
            str, strawberry.argument(description="Target code system URL.")
        ],
    ) -> TerminologyTranslationResult:
        client, token = _call(info)
        raw = await client.translate(system, code, target_system, token=token)
        return TerminologyTranslationResult(
            found=raw["found"],
            source_system=raw["source_system"],
            source_code=raw["source_code"],
            target_system=raw["target_system"],
            source_concept=_concept(raw.get("source_concept")),
            translations=[
                TerminologyTranslation(
                    concept=_concept(t["concept"]),
                    equivalence=str(t["equivalence"]),
                    confidence=t.get("confidence"),
                )
                for t in raw.get("translations", [])
            ],
        )

    @strawberry.field(
        name="terminologyCodeSystems",
        description="Every code system loaded into the terminology service.",
    )
    @translate_errors
    async def terminology_code_systems(
        self, info: strawberry.types.Info
    ) -> list[TerminologyCodeSystem]:
        client, token = _call(info)
        raw = await client.list_code_systems(token=token)
        return [_code_system(c) for c in raw.get("data", [])]

    @strawberry.field(
        name="terminologyValueSets",
        description="Value sets, optionally filtered by name, title or canonical URL.",
    )
    @translate_errors
    async def terminology_value_sets(
        self,
        info: strawberry.types.Info,
        q: Annotated[
            str | None,
            strawberry.argument(description="Keyword in name, title or canonical URL."),
        ] = None,
        limit: _Limit = 50,
        offset: _Offset = 0,
    ) -> TerminologyValueSetList:
        client, token = _call(info)
        raw = await client.list_value_sets(q, limit, offset, token=token)
        return TerminologyValueSetList(
            total=raw["total"],
            limit=raw["limit"],
            offset=raw["offset"],
            value_sets=[_value_set(v) for v in raw.get("data", [])],
        )

    @strawberry.field(
        name="expandTerminologyValueSetByUrl",
        description=(
            "The concepts of one value set, found by its canonical URL (for example "
            "`https://hms.drgodly.com/fhir/ValueSet/kumaran-orderable-services`), in ONE call: no id "
            "lookup first. Each concept carries the definition the terminology service stores. An "
            "unknown URL is a 404 error."
        ),
    )
    @translate_errors
    async def expand_terminology_value_set_by_url(
        self,
        info: strawberry.types.Info,
        url: Annotated[
            str, strawberry.argument(description="Canonical URL of the value set.")
        ],
        q: Annotated[
            str | None, strawberry.argument(description="Text filter within the set.")
        ] = None,
        limit: _Limit = 50,
        offset: _Offset = 0,
    ) -> TerminologyUrlExpansion:
        client, token = _call(info)
        raw = await client.expand_value_set_by_url(url, q, limit, offset, token=token)
        expansion = raw.get("expansion") or {}
        contains = expansion.get("contains") or []

        # The FHIR operation answers system, code and display only. The definitions (and the
        # concept ids and system names) come from one batch lookup, so the caller still makes
        # ONE call. A code the lookup does not find keeps what the expansion said.
        found: dict[tuple[str, str], dict] = {}
        if contains:
            batch = await client.lookup_batch(
                [{"system": c.get("system", ""), "code": c["code"]} for c in contains],
                token=token,
            )
            for item in batch.get("results", []):
                concept = item.get("concept") if item.get("found") else None
                if concept:
                    found[(concept.get("system", ""), concept["code"])] = concept

        concepts: list[TerminologyConcept] = []
        for c in contains:
            known = found.get((c.get("system", ""), c["code"]))
            concepts.append(
                _concept(known)
                if known
                else TerminologyConcept(
                    id=0,
                    code=c["code"],
                    display=c.get("display", ""),
                    system=c.get("system", ""),
                )
            )

        return TerminologyUrlExpansion(
            url=raw.get("url", url),
            name=raw.get("name"),
            title=raw.get("title"),
            version=raw.get("version"),
            total=expansion.get("total", len(concepts)),
            limit=limit,
            offset=offset,
            concepts=concepts,
        )

    @strawberry.field(
        name="validateCodeInValueSet",
        description=(
            "Is this code a member of the value set with this canonical URL (FHIR "
            "`ValueSet/$validate-code`)? Use it to check a code an AI model or a client suggested "
            "before saving it. A code outside the set answers `result: false`; an unknown value set "
            "is an error."
        ),
    )
    @translate_errors
    async def validate_code_in_value_set(
        self,
        info: strawberry.types.Info,
        url: Annotated[
            str, strawberry.argument(description="Canonical URL of the value set.")
        ],
        system: Annotated[
            str, strawberry.argument(description="Canonical URL of the code system.")
        ],
        code: Annotated[str, strawberry.argument(description="The code.")],
    ) -> ValueSetCodeValidation:
        client, token = _call(info)
        raw = await client.validate_code_in_value_set(url, system, code, token=token)
        return ValueSetCodeValidation(
            result=bool(raw.get("result")),
            message=raw.get("message", ""),
            display=raw.get("display"),
        )

    @strawberry.field(
        name="expandTerminologyValueSet",
        description=(
            "The concepts of one value set, by its id (from `terminologyValueSets`). An unknown "
            "id is a 404 error."
        ),
    )
    @translate_errors
    async def expand_terminology_value_set(
        self,
        info: strawberry.types.Info,
        value_set_id: Annotated[
            int, strawberry.argument(description="Id of the value set.")
        ],
        q: Annotated[
            str | None, strawberry.argument(description="Text filter within the set.")
        ] = None,
        limit: _Limit = 50,
        offset: _Offset = 0,
    ) -> TerminologyValueSetExpansion:
        client, token = _call(info)
        raw = await client.expand_value_set(value_set_id, q, limit, offset, token=token)
        return TerminologyValueSetExpansion(
            value_set=_value_set(raw["value_set"]),
            total=raw["total"],
            limit=raw["limit"],
            offset=raw["offset"],
            concepts=_concepts(raw.get("concepts")),
        )
