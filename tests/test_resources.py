"""
Every resource on the gateway: the catalog, the schema built from it, and what each operation
sends to each connector.

The behaviour is shared code (app.gql.fhir.resource), so these tests run it once per catalog entry with
a fake connector: a resource added to the catalog is covered without writing anything here.
"""

import asyncio
from types import SimpleNamespace

import pytest

from app.gql.fhir.resource.extras import EXTRAS, permission_name

from app.connectors.translator_registry import translator_for
from app.core.config import settings
from app.gql.fhir.resource import names_for
from app.gql.fhir.resource.search_args import graphql_name
from app.gql.fhir.schema import schema
from app.schemas.fhir.resource_catalog import CATALOG

KEYS = sorted(CATALOG)

# A caller holding every permission of every resource.
USER = {
    "sub": "u1",
    "activeOrganizationId": "org1",
    "permissions": [
        f"{permission_name(key)}:{action}"
        for key in KEYS
        for action in ("read", "create", "update", "delete")
    ],
}


class FakeConnector:
    """Records every call and answers a search with a Bundle, anything else with a resource."""

    def __init__(self, resource_type: str) -> None:
        self.resource = {"resourceType": resource_type, "id": "1"}
        self.calls: list[tuple] = []

    async def get(self, path, *, accept=None, actor=None, params=None):
        self.calls.append(("get", path, params))
        if params is None:
            return self.resource
        return {
            "resourceType": "Bundle",
            "total": 1,
            "entry": [{"resource": self.resource, "search": {"mode": "match"}}],
        }

    async def post(self, path, body, **kw):
        self.calls.append(("post", path, body))
        return self.resource

    async def patch(self, path, body, **kw):
        self.calls.append(("patch", path, body))
        return self.resource

    async def delete(self, path, actor=None):
        self.calls.append(("delete", path, None))


def run(query: str, connector: FakeConnector, user: dict = USER):
    """Execute one operation with the fake connector wired in as the container's client."""
    container = SimpleNamespace(core=SimpleNamespace(fhir_client=lambda: connector))
    request = SimpleNamespace(
        state=SimpleNamespace(user=user, token="t"),
        app=SimpleNamespace(container=container),
    )
    return asyncio.run(
        schema.execute(query, context_value=SimpleNamespace(request=request))
    )


def expected_path(key: str, connector: str) -> str:
    """The collection path each backend uses."""
    spec = CATALOG[key]
    return spec.path if connector == "internal" else f"/{spec.resource_type}"


def test_every_server_resource_is_in_the_catalog_and_the_schema():
    assert len(CATALOG) == 94
    sdl = schema.as_str()
    for spec in CATALOG.values():
        names = names_for(spec)
        operations = [
            f"getFhir{names.singular}(",
            f"searchFhir{names.plural}(",
            f"createFhir{names.singular}(",
        ]
        updates = [f"updateFhir{names.singular}(", f"deleteFhir{names.singular}("]
        for operation in operations:
            assert operation in sdl, operation
        # An append-only resource (AuditEvent) has no update or delete, as on fhir-server.
        for operation in updates:
            assert (operation in sdl) is (not EXTRAS[spec.key].append_only
                                          if spec.key in EXTRAS else True), operation


@pytest.mark.parametrize("key", KEYS)
def test_every_search_parameter_is_a_typed_argument(key):
    spec = CATALOG[key]
    names = names_for(spec)
    field = schema._schema.query_type.fields[f"searchFhir{names.plural}"]
    for param in spec.params:
        argument = field.args[graphql_name(param.name)]
        assert argument.description and param.name in argument.description


@pytest.mark.parametrize("connector", ["internal", "medplum"])
@pytest.mark.parametrize("key", KEYS)
def test_operations_reach_the_connector(key, connector, monkeypatch):
    """Read, search (with every typed argument) and delete, on both connectors."""
    monkeypatch.setattr(settings.connectors, "active", connector)
    spec = CATALOG[key]
    names = names_for(spec)
    base = expected_path(key, connector)
    fake = FakeConnector(spec.resource_type)

    result = run(f'{{ getFhir{names.singular}(id:"1"){{ id }} }}', fake)
    assert result.errors is None, result.errors
    assert fake.calls[-1] == ("get", f"{base}/1", None)

    # Every parameter at once: each must go out under its FHIR name.
    arguments = ", ".join(
        f"{graphql_name(p.name)}: "
        + (
            "true"
            if str(
                schema._schema.query_type.fields[f"searchFhir{names.plural}"]
                .args[graphql_name(p.name)]
                .type
            )
            == "Boolean"
            else '"x"'
        )
        for p in spec.params
    )
    attribute = names.plural_attr
    result = run(
        f'{{ searchFhir{names.plural}(id:"1"{", " if arguments else ""}{arguments}, count:5)'
        f"{{ total {attribute} {{ id }} included nextOffset warnings }} }}",
        fake,
    )
    assert result.errors is None, result.errors
    assert result.data[f"searchFhir{names.plural}"][attribute] == [{"id": "1"}]
    _, path, params = fake.calls[-1]
    assert path == base and params["_count"] == ["5"] and params["_id"] == ["1"]
    assert {p.name for p in spec.params} <= set(params)

    if spec.key in EXTRAS and EXTRAS[spec.key].append_only:
        # No delete mutation exists for an append-only resource.
        result = run(f'mutation {{ deleteFhir{names.singular}(id:"1") }}', fake)
        assert result.errors and "deleteFhir" in result.errors[0].message
        return

    result = run(f'mutation {{ deleteFhir{names.singular}(id:"1") }}', fake)
    assert result.errors is None, result.errors
    assert fake.calls[-1] == ("delete", f"{base}/1", None)


@pytest.mark.parametrize("key", KEYS)
def test_a_caller_without_the_permission_is_refused(key):
    names = names_for(CATALOG[key])
    fake = FakeConnector(CATALOG[key].resource_type)
    result = run(
        f'{{ getFhir{names.singular}(id:"1"){{ id }} }}',
        fake,
        user={**USER, "permissions": []},
    )
    assert result.errors and f"{permission_name(key)}:read" in result.errors[0].message
    assert not fake.calls


def test_a_connector_without_the_resource_says_so(monkeypatch):
    monkeypatch.setattr(settings.connectors, "active", "epic")
    assert translator_for(CATALOG["organization"]).list_path() == "/Organization"
    result = run('{ getFhirPatient(id:"1"){ id } }', FakeConnector("Patient"))
    assert result.errors and "not supported on the 'epic'" in result.errors[0].message
