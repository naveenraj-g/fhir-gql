"""
The medplum connector's wire translation. One class serves every resource (resource.py),
configured with the resource's catalog entry; see app.connectors.base.ResourceWireTranslator.
"""

from app.connectors.medplum.translators.resource import MedplumResourceTranslator

__all__ = ["MedplumResourceTranslator"]
