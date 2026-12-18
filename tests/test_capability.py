"""
The CapabilityStatement (app.gql.fhir.capability) must describe exactly the resources the GraphQL
schema serves, with the operations its fields really offer.
"""

from app.core.config import settings
from app.gql.fhir.capability import build_capability_statement
from app.gql.fhir.schema import _enabled_resources, schema
from app.schemas.fhir.resource_catalog import CATALOG

STATEMENT = build_capability_statement("http://gateway.test")
RESOURCES = {r["type"]: r for r in STATEMENT["rest"][0]["resource"]}


def test_statement_header():
    assert STATEMENT["resourceType"] == "CapabilityStatement"
    assert STATEMENT["fhirVersion"] == "4.0.1"
    assert STATEMENT["implementation"]["url"] == "http://gateway.test"


def test_lists_every_enabled_resource_and_nothing_else():
    expected = {CATALOG[k].resource_type for k in _enabled_resources()}
    assert set(RESOURCES) == expected
    # Every enabled resource, so the statement tracks the config.
    assert len(RESOURCES) == len(set(settings.routes.enabled) & set(CATALOG))


def test_interactions_match_the_graphql_fields():
    queries = {f.python_name for f in schema.get_type_by_name("Query").fields}
    mutations = {f.python_name for f in schema.get_type_by_name("Mutation").fields}
    for key in _enabled_resources():
        codes = {
            i["code"] for i in RESOURCES[CATALOG[key].resource_type]["interaction"]
        }
        assert ("read" in codes) == (f"get_fhir_{key}" in queries), key
        assert ("search-type" in codes) == (f"search_fhir_{key}" in queries or any(
            q.startswith("search_fhir_") and q.endswith(key) for q in queries
        )), key
        assert ("create" in codes) == (f"create_fhir_{key}" in mutations), key
        assert ("update" in codes) == (f"update_fhir_{key}" in mutations), key
        assert ("delete" in codes) == (f"delete_fhir_{key}" in mutations), key


def test_audit_event_is_append_only():
    codes = {i["code"] for i in RESOURCES["AuditEvent"]["interaction"]}
    assert codes == {"read", "create", "search-type"}


def test_search_params_include_the_common_ones_and_the_resources_own():
    names = {p["name"] for p in RESOURCES["Patient"]["searchParam"]}
    assert {"_id", "_lastUpdated"} <= names
    assert {p.name for p in CATALOG["patient"].params} <= names
