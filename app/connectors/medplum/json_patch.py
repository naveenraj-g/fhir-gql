"""Shared RFC 6902 JSON Patch helper for Medplum's PATCH endpoint.

FHIR R4's PATCH interaction (hl7.org/fhir/R4/http.html#patch) does not
accept a plain resource body — Medplum enforces this and rejects one
outright with a 400 "Invalid patch body" (confirmed live: every one of
this gateway's `updateFhirX` mutations hit this before the fix, since
every medplum translator's `to_wire_patch()` previously just returned
`{"resourceType": X, **data}`, a full-resource-shaped dict, not a patch
document).

Medplum supports JSON Patch (rfc-editor.org/rfc/rfc6902), sent as a
top-level array with `Content-Type: application/json-patch+json` (set by
MedplumConnector.patch(), not here), so every top-level field this gateway
wants to change becomes one "add" operation — RFC 6902's "add" on an
*existing* member also replaces it, so this is correct whether the field
already exists or is being set for the first time; "replace" would fail
outright for the latter case.
"""


def to_json_patch(data: dict) -> list[dict]:
    """Canonical FHIR field-replacement dict -> RFC 6902 JSON Patch array.

    Every supplied key gets its own "add" op (which also replaces an existing value). A key whose
    value is `None` means "clear this element" (an explicit null in the GraphQL update, see
    app.gql.fhir.fhir_types.patch_input_to_dict) and becomes a "remove" op instead. Note RFC 6902 makes
    "remove" of a path that does not exist an error, so a client should only clear an element the
    record actually has."""
    return [
        {"op": "remove", "path": f"/{key}"}
        if value is None
        else {"op": "add", "path": f"/{key}", "value": value}
        for key, value in data.items()
    ]
