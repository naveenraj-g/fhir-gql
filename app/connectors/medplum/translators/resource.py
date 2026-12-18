"""
Medplum wire translation, for every resource (see
app.connectors.base.ResourceWireTranslator for the contract).

Medplum is FHIR-native, so the canonical paths, search parameters and bodies are its real ones -
a pass-through in every direction except PATCH, which Medplum accepts only as an RFC 6902 JSON
Patch array (see app.connectors.medplum.json_patch).
"""

# Shared with the internal translator: both backends speak FHIR R4 search.
from app.connectors.fhir_search import build_search_params
from app.connectors.medplum.json_patch import to_json_patch
from app.schemas.fhir.resource_spec import ResourceSpec


class MedplumResourceTranslator:
    """medplum. See module docstring - near pure pass-through."""

    accept = None  # MedplumConnector's Content-Type is already fixed to FHIR.

    def __init__(self, spec: ResourceSpec) -> None:
        """Translate for the one resource `spec` describes."""
        self._spec = spec

    def item_path(self, resource_id: str) -> str:
        """The canonical FHIR instance path."""
        return f"/{self._spec.resource_type}/{resource_id}"

    def list_path(self) -> str:
        """The canonical FHIR type path (search and create)."""
        return f"/{self._spec.resource_type}"

    def search_params(self, **search) -> dict[str, list[str]]:
        """FHIR R4 search arguments -> query parameters, unchanged (see
        app.connectors.fhir_search.build_search_params for the keyword arguments)."""
        return build_search_params(**search)

    def from_wire(self, raw: dict) -> dict:
        """Medplum's response is canonical FHIR R4."""
        return raw

    def to_wire_create(self, data: dict) -> dict:
        """The canonical FHIR document, stamped with its resourceType."""
        return {"resourceType": self._spec.resource_type, **data}

    def to_wire_patch(self, data: dict) -> list[dict]:
        """The supplied top-level elements, as JSON Patch "add" operations."""
        return to_json_patch(data)
