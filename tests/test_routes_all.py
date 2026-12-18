"""`routes.enabled: [all]` expands to every catalog resource plus the terminology queries."""

from app.core.config import RoutesConfig
from app.schemas.fhir.resource_catalog import CATALOG


def test_all_expands_to_the_whole_catalog():
    enabled = RoutesConfig(enabled=["all"]).enabled
    assert set(CATALOG) <= set(enabled)
    assert "terminology" in enabled
    assert "all" not in enabled


def test_all_keeps_other_names_and_a_plain_list_is_untouched():
    assert "fhir_profile" in RoutesConfig(enabled=["fhir_profile", "all"]).enabled
    assert RoutesConfig(enabled=["patient"]).enabled == ["patient"]
