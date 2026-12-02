import dataclasses

import pytest

from m365cra.model import UNKNOWN_LABEL, Grant, Label, Link, Principal, Site, tier_rank


def test_unknown_sensitivity_ranks_as_high():
    assert UNKNOWN_LABEL.rank == tier_rank("highly_confidential") == 4
    assert UNKNOWN_LABEL.is_unknown


def test_label_source_unknown_forces_unknown_tier():
    with pytest.raises(ValueError):
        Label("x", "x", tier="public", source="unknown")
    with pytest.raises(ValueError):
        Label("x", "x", tier="secret")


def test_model_is_frozen():
    s = Site("s1", "HR", "HR")
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.name = "other"  # type: ignore[misc]


def test_enums_are_validated():
    with pytest.raises(ValueError):
        Principal("p", kind="robot")
    with pytest.raises(ValueError):
        Link("l", "i", scope="tenant")
    with pytest.raises(ValueError):
        Site("s", "n", "d", assessment_status="maybe")


def test_grant_source():
    assert Grant("u", "i", inherited_from="site").source == "inherited"
    assert Grant("u", "i").source == "direct"
