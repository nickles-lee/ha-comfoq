"""Test the airflow preset ordering."""

from __future__ import annotations

from custom_components.comfoq.flows import flow_state


def test_flow_limits_keep_the_presets_in_order() -> None:
    """Test that each preset is limited by its neighbours."""
    state = flow_state({"away": 90, "low": 125, "medium": 200, "high": 300}, 90, 480, 5)

    assert state.values == {"away": 90, "low": 125, "medium": 200, "high": 300}
    assert state.limits == {
        "away": (90, 125),
        "low": (90, 200),
        "medium": (125, 300),
        "high": (200, 480),
    }
    assert state.step == 5


def test_flow_limits_fall_back_when_the_unit_reports_out_of_order() -> None:
    """Test that a unit that reports an impossible order still leaves a usable range."""
    state = flow_state({"away": 200, "low": 100, "medium": 150, "high": 120}, 90, 480, 5)

    # The values are clamped to the unit's absolute range, and no slot gets an inverted range.
    assert all(low <= high for low, high in state.limits.values())
    assert state.limits["low"] == (90, 480)
