"""
Picks the wire translator for a resource on the active connector - the translation-layer
counterpart of app.connectors.registry.CONNECTORS (the connectors' HTTP implementations).

* `internal` and `medplum` support every resource in the catalog, through one translator class
  each.
* `openemr`, `epic` and `oracle_health` support only the resources listed for them below, each
  with its own translator. Asking one of them for any other resource is a clear error, not a
  request the backend was never checked against.

Supporting another resource on one of those connectors means: write its translator under
app/connectors/<connector>/translators/ and add it to `_SPECIFIC`.
"""

from fastapi import HTTPException, status

from app.connectors.base import ResourceWireTranslator
from app.connectors.epic.translators import (
    EpicLocationTranslator,
    EpicOrganizationTranslator,
)
from app.connectors.internal.translators import InternalResourceTranslator
from app.connectors.medplum.translators import MedplumResourceTranslator
from app.connectors.openemr.translators import (
    OpenEmrLocationTranslator,
    OpenEmrOrganizationTranslator,
)
from app.connectors.oracle_health.translators import (
    OracleHealthLocationTranslator,
    OracleHealthOrganizationTranslator,
)
from app.core.config import settings
from app.schemas.fhir.resource_spec import ResourceSpec

# Connectors whose one translator class handles every resource.
_GENERIC = {
    "internal": InternalResourceTranslator,
    "medplum": MedplumResourceTranslator,
}

# connector -> resource key -> translator, for connectors supported resource by resource.
_SPECIFIC: dict[str, dict[str, ResourceWireTranslator]] = {
    "openemr": {
        "organization": OpenEmrOrganizationTranslator(),
        "location": OpenEmrLocationTranslator(),
    },
    "epic": {
        "organization": EpicOrganizationTranslator(),
        "location": EpicLocationTranslator(),
    },
    "oracle_health": {
        "organization": OracleHealthOrganizationTranslator(),
        "location": OracleHealthLocationTranslator(),
    },
}


def translator_for(spec: ResourceSpec) -> ResourceWireTranslator:
    """The translator for `spec` on whichever connector `connectors.active` selects.

    Raises HTTPException(501) when that connector does not support the resource; resolvers
    turn it into a GraphQL error."""
    connector = settings.connectors.active
    if connector in _GENERIC:
        return _GENERIC[connector](spec)
    translator = _SPECIFIC.get(connector, {}).get(spec.key)
    if translator is None:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=(
                f"{spec.resource_type} is not supported on the '{connector}' connector."
            ),
        )
    return translator
