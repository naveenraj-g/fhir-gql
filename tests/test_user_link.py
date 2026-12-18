"""
Patient and Practitioner can be linked to the IAM user who acts as that record. fhir-server serves
that through `GET|PUT|DELETE /{id}/user`, `GET /me` and `POST /patients?link_me=true`; the gateway
mirrors each as a GraphQL field. These tests run them against a fake connector, so they check what
the gateway sends (path, body, permission) without a backend.
"""

import pytest

from app.core.config import settings
from app.gql.fhir.schema import schema
from tests.test_resources import USER, FakeConnector, run

# resource key -> (type, plural, the id field fhir-server answers the link with)
CASES = {
    "patient": ("Patient", "Patients", "patient_id", "/patients"),
    "practitioner": ("Practitioner", "Practitioners", "practitioner_id", "/practitioners"),
}

# A caller who may also link users (a separate permission from update).
LINKER = {
    **USER,
    "permissions": [
        *USER["permissions"],
        "patient:link",
        "practitioner:link",
    ],
}


class LinkConnector(FakeConnector):
    """Answers the user-link route with fhir-server's `{<resource>_id, user_id}` object."""

    def __init__(self, resource_type: str, id_field: str) -> None:
        super().__init__(resource_type)
        self.id_field = id_field

    async def get(self, path, *, accept=None, actor=None, params=None):
        if path.endswith("/user"):
            self.calls.append(("get", path, params))
            return {self.id_field: 10000, "user_id": "user-abc"}
        return await super().get(path, accept=accept, actor=actor, params=params)

    async def put(self, path, body, actor=None):
        self.calls.append(("put", path, body))
        return {self.id_field: 10000, "user_id": body["user_id"]}


@pytest.fixture(autouse=True)
def internal(monkeypatch):
    """fhir-server is the one backend that has the user link."""
    monkeypatch.setattr(settings.connectors, "active", "internal")


@pytest.mark.parametrize("key", CASES)
def test_the_fields_exist_on_patient_and_practitioner_only(key):
    resource, plural, _, _ = CASES[key]
    sdl = schema.as_str()
    for field in (
        f"searchMyFhir{plural}(",
        f"getFhir{resource}UserLink(",
        f"linkFhir{resource}User(",
        f"unlinkFhir{resource}User(",
    ):
        assert field in sdl, field
    # Nothing else gets them.
    assert "searchMyFhirObservations(" not in sdl
    assert "linkFhirObservationUser(" not in sdl
    # linkMe is on Patient's create only, as on fhir-server.
    create = schema._schema.mutation_type.fields[f"createFhir{resource}"]
    assert ("linkMe" in create.args) is (key == "patient")


@pytest.mark.parametrize("key", CASES)
def test_search_my_uses_the_me_route_with_the_same_arguments(key):
    resource, plural, id_field, path = CASES[key]
    fake = LinkConnector(resource, id_field)
    attribute = plural[:1].lower() + plural[1:]
    result = run(
        f'{{ searchMyFhir{plural}(id:"1", count:5) {{ total {attribute} {{ id }} }} }}',
        fake,
    )
    assert result.errors is None, result.errors
    assert result.data[f"searchMyFhir{plural}"][attribute] == [{"id": "1"}]
    method, called, params = fake.calls[-1]
    assert (method, called) == ("get", f"{path}/me")
    assert params["_count"] == ["5"] and params["_id"] == ["1"]


@pytest.mark.parametrize("key", CASES)
def test_get_the_link(key):
    resource, _, id_field, path = CASES[key]
    fake = LinkConnector(resource, id_field)
    result = run(
        f'{{ getFhir{resource}UserLink(id:"10000") {{ resourceId userId }} }}', fake
    )
    assert result.errors is None, result.errors
    assert result.data[f"getFhir{resource}UserLink"] == {
        "resourceId": "10000",
        "userId": "user-abc",
    }
    assert fake.calls[-1] == ("get", f"{path}/10000/user", None)


@pytest.mark.parametrize("key", CASES)
def test_link_and_unlink_send_the_user_and_need_the_link_permission(key):
    resource, _, id_field, path = CASES[key]
    fake = LinkConnector(resource, id_field)

    result = run(
        f'mutation {{ linkFhir{resource}User(id:"10000", userId:"user-9") '
        "{ resourceId userId } }",
        fake,
        user=LINKER,
    )
    assert result.errors is None, result.errors
    assert result.data[f"linkFhir{resource}User"] == {
        "resourceId": "10000",
        "userId": "user-9",
    }
    assert fake.calls[-1] == ("put", f"{path}/10000/user", {"user_id": "user-9"})

    result = run(
        f'mutation {{ unlinkFhir{resource}User(id:"10000") }}', fake, user=LINKER
    )
    assert result.errors is None, result.errors
    assert result.data[f"unlinkFhir{resource}User"] is True
    assert fake.calls[-1] == ("delete", f"{path}/10000/user", None)

    # update/delete permission is not enough: linking has its own.
    refused = LinkConnector(resource, id_field)
    for mutation in (
        f'linkFhir{resource}User(id:"10000", userId:"u") {{ userId }}',
        f'unlinkFhir{resource}User(id:"10000")',
    ):
        result = run(f"mutation {{ {mutation} }}", refused, user=USER)
        assert result.errors and f"{key}:link" in result.errors[0].message
    assert not refused.calls


def test_create_patient_with_link_me_sends_the_flag():
    fake = LinkConnector("Patient", "patient_id")
    result = run(
        "mutation { createFhirPatient(input: {active: true}, linkMe: true) { id } }", fake
    )
    assert result.errors is None, result.errors
    method, path, body = fake.calls[-1]
    assert (method, path) == ("post", "/patients?link_me=true")
    assert body["resourceType"] == "Patient"

    # Without it the path is the plain collection, as before.
    result = run("mutation { createFhirPatient(input: {active: true}) { id } }", fake)
    assert result.errors is None, result.errors
    assert fake.calls[-1][1] == "/patients"


@pytest.mark.parametrize("key", CASES)
def test_other_connectors_say_it_is_not_supported(key, monkeypatch):
    resource, plural, id_field, _ = CASES[key]
    monkeypatch.setattr(settings.connectors, "active", "medplum")
    fake = LinkConnector(resource, id_field)
    queries = [
        f"{{ searchMyFhir{plural}(count:1) {{ total }} }}",
        f'{{ getFhir{resource}UserLink(id:"1") {{ userId }} }}',
        f'mutation {{ linkFhir{resource}User(id:"1", userId:"u") {{ userId }} }}',
        f'mutation {{ unlinkFhir{resource}User(id:"1") }}',
    ]
    for query in queries:
        result = run(query, fake, user=LINKER)
        assert result.errors and "not supported on the 'medplum'" in result.errors[0].message
    assert not fake.calls
