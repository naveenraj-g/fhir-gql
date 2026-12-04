"""
The internal connector's wire translation. One class serves every resource (resource.py),
configured with the resource's catalog entry; see app.connectors.base.ResourceWireTranslator.
"""

from app.connectors.internal.translators.resource import InternalResourceTranslator

__all__ = ["InternalResourceTranslator"]
