"""
internal (fhir-server) wire translation, for every resource (see
app.connectors.base.ResourceWireTranslator for the contract).

fhir-server's create and patch bodies are genuine FHIR R4 JSON (each resource is stored whole and
served back the same way) and its search is genuine FHIR R4 search, so the canonical shape passes
through unchanged in both directions. The only differences from FHIR REST conventions are
fhir-server's own collection paths (`/healthcare-services`, not `/HealthcareService`), which come
from the resource catalog, and PATCH: a plain partial object (merge-patch on top-level elements -
a supplied list or object replaces the stored value wholesale), where Medplum needs an RFC 6902
JSON Patch array.
"""

# Shared with the medplum translator: both backends speak FHIR R4 search.
from app.connectors.fhir_search import build_search_params
from app.schemas.fhir.resource_spec import ResourceSpec


class InternalResourceTranslator:
    """internal (fhir-server). See module docstring."""

    # fhir-server serves these resources as FHIR JSON regardless; sent anyway so the request
    # states what it wants.
    accept = "application/fhir+json"

    def __init__(self, spec: ResourceSpec) -> None:
        """Translate for the one resource `spec` describes."""
        self._spec = spec

    def item_path(self, resource_id: str) -> str:
        """GET-by-id / PATCH / DELETE path."""
        return f"{self._spec.path}/{resource_id}"

    def list_path(self) -> str:
        """Search (GET) and create (POST) path."""
        return self._spec.path

    def me_path(self) -> str:
        """The search restricted to the caller's own linked records (Patient, Practitioner)."""
        return f"{self._spec.path}/me"

    def user_link_path(self, resource_id: str) -> str:
        """The end-user link of one record: GET shows it, PUT sets it, DELETE clears it."""
        return f"{self._spec.path}/{resource_id}/user"

    def search_params(self, **search) -> dict[str, list[str]]:
        """FHIR R4 search arguments -> query parameters, unchanged (see
        app.connectors.fhir_search.build_search_params for the keyword arguments)."""
        return build_search_params(**search)

    def from_wire(self, raw: dict) -> dict:
        """fhir-server's response already is canonical FHIR R4."""
        return raw

    def to_wire_create(self, data: dict) -> dict:
        """The canonical FHIR document, stamped with its resourceType."""
        return {"resourceType": self._spec.resource_type, **data}

    def to_wire_patch(self, data: dict) -> dict:
        """The supplied top-level elements, as a merge-patch body."""
        return data
