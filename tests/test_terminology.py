"""
The terminology queries (app.gql.fhir.terminology), run against a fake terminology client.

They check that each query reaches the right client method with the right arguments, that the
caller's bearer token is forwarded (fhir-server requires one), and that the JSON the service
returns comes back as typed GraphQL fields.
"""

import asyncio
from types import SimpleNamespace

from app.gql.fhir.schema import schema

CONCEPT = {
    "id": 7,
    "code": "E11",
    "display": "Type 2 diabetes mellitus",
    "definition": None,
    "active": True,
    "system": "http://hl7.org/fhir/sid/icd-10-cm",
    "system_name": "ICD-10-CM",
}
VALUE_SET = {
    "id": 3,
    "canonical_url": "http://hl7.org/fhir/ValueSet/condition-clinical",
    "name": "condition-clinical",
    "binding_strength": "required",
    "active": True,
}
CODE_SYSTEM = {
    "id": 1,
    "canonical_url": "http://snomed.info/sct",
    "name": "snomed",
    "active": True,
}


class FakeTerminology:
    """Records each call (method, positional args, token) and answers with canned JSON."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    async def search(self, q, system, limit, offset, token=None):
        self.calls.append(("search", (q, system, limit, offset), token))
        return {"total": 1, "limit": limit, "offset": offset, "data": [CONCEPT]}

    async def get_concepts_for_field(self, resource, field, q, limit, offset, token=None):
        self.calls.append(("field", (resource, field, q, limit, offset), token))
        return {
            "resource": resource,
            "field": field,
            "value_set": VALUE_SET,
            "binding_strength": "required",
            "multiple_allowed": False,
            "total": 1,
            "limit": limit,
            "offset": offset,
            "concepts": [CONCEPT],
        }

    async def lookup(self, system, code, token=None):
        self.calls.append(("lookup", (system, code), token))
        return {"found": True, "concept": CONCEPT, "code_system": CODE_SYSTEM}

    async def lookup_batch(self, items, token=None):
        self.calls.append(("batch", tuple(map(tuple, (i.items() for i in items))), token))
        return {"results": [{"found": False} for _ in items]}

    async def validate(self, resource, field, system, code, token=None):
        self.calls.append(("validate", (resource, field, system, code), token))
        return {
            "valid": True,
            "in_value_set": False,
            "binding_strength": "extensible",
            "message": "not in the set",
        }

    async def translate(self, system, code, target_system, token=None):
        self.calls.append(("translate", (system, code, target_system), token))
        return {
            "found": True,
            "source_concept": CONCEPT,
            "source_system": system,
            "source_code": code,
            "target_system": target_system,
            "translations": [
                {"concept": CONCEPT, "equivalence": "equivalent", "confidence": 0.9}
            ],
        }

    async def list_code_systems(self, token=None):
        self.calls.append(("code_systems", (), token))
        return {"total": 1, "data": [CODE_SYSTEM]}

    async def list_value_sets(self, q, limit, offset, token=None):
        self.calls.append(("value_sets", (q, limit, offset), token))
        return {"total": 1, "limit": limit, "offset": offset, "data": [VALUE_SET]}

    async def expand_value_set(self, value_set_id, q, limit, offset, token=None):
        self.calls.append(("expand", (value_set_id, q, limit, offset), token))
        return {
            "value_set": VALUE_SET,
            "total": 1,
            "limit": limit,
            "offset": offset,
            "concepts": [CONCEPT],
        }


def run(query: str, client: FakeTerminology):
    """Execute one query with the fake client wired in as the container's terminology client."""
    container = SimpleNamespace(core=SimpleNamespace(terminology_client=lambda: client))
    request = SimpleNamespace(
        state=SimpleNamespace(user={"sub": "u1"}, token="caller-jwt"),
        app=SimpleNamespace(container=container),
    )
    return asyncio.run(
        schema.execute(query, context_value=SimpleNamespace(request=request))
    )


def test_search_forwards_the_token_and_types_the_result():
    fake = FakeTerminology()
    result = run(
        '{ searchTerminologyConcepts(q: "diabetes", limit: 5) '
        "{ total concepts { code display systemName } } }",
        fake,
    )
    assert result.errors is None, result.errors
    assert result.data["searchTerminologyConcepts"]["concepts"] == [
        {"code": "E11", "display": "Type 2 diabetes mellitus", "systemName": "ICD-10-CM"}
    ]
    assert fake.calls == [("search", ("diabetes", None, 5, 0), "caller-jwt")]


def test_concepts_for_a_field_and_validation():
    fake = FakeTerminology()
    result = run(
        '{ terminologyConceptsForField(resource: "Condition", field: "clinicalStatus") '
        "{ bindingStrength valueSet { name } concepts { code } } "
        'validateTerminologyCode(resource: "Condition", field: "clinicalStatus", '
        'system: "s", code: "c") { valid inValueSet message } }',
        fake,
    )
    assert result.errors is None, result.errors
    assert result.data["terminologyConceptsForField"]["valueSet"] == {
        "name": "condition-clinical"
    }
    assert result.data["validateTerminologyCode"] == {
        "valid": True,
        "inValueSet": False,
        "message": "not in the set",
    }
    assert {c[0] for c in fake.calls} == {"field", "validate"}
    assert all(c[2] == "caller-jwt" for c in fake.calls)


def test_lookup_one_and_many():
    fake = FakeTerminology()
    result = run(
        '{ lookupTerminologyConcept(system: "s", code: "E11") '
        "{ found concept { display } codeSystem { name } } "
        'lookupTerminologyConcepts(items: [{system: "s", code: "a"}, {system: "s", code: "b"}]) '
        "{ found } }",
        fake,
    )
    assert result.errors is None, result.errors
    assert result.data["lookupTerminologyConcept"]["codeSystem"] == {"name": "snomed"}
    assert result.data["lookupTerminologyConcepts"] == [{"found": False}, {"found": False}]


def test_translate_code_systems_and_value_sets():
    fake = FakeTerminology()
    result = run(
        '{ translateTerminologyConcept(system: "a", code: "x", targetSystem: "b") '
        "{ found translations { equivalence confidence concept { code } } } "
        "terminologyCodeSystems { canonicalUrl } "
        'terminologyValueSets(q: "cond") { total valueSets { id } } '
        "expandTerminologyValueSet(valueSetId: 3) { valueSet { name } concepts { code } } }",
        fake,
    )
    assert result.errors is None, result.errors
    data = result.data
    assert data["translateTerminologyConcept"]["translations"] == [
        {"equivalence": "equivalent", "confidence": 0.9, "concept": {"code": "E11"}}
    ]
    assert data["terminologyCodeSystems"] == [{"canonicalUrl": "http://snomed.info/sct"}]
    assert data["terminologyValueSets"] == {"total": 1, "valueSets": [{"id": 3}]}
    assert data["expandTerminologyValueSet"]["concepts"] == [{"code": "E11"}]
    assert ("expand", (3, None, 50, 0), "caller-jwt") in fake.calls
