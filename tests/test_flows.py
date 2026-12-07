"""Test the airflow preset ordering."""

from __future__ import annotations

import pytest
from aiocomfoconnect.properties import PropertyConstraints
from custom_components.comfoq.flows import flow_state


def constraints(
    away: PropertyConstraints,
    low: PropertyConstraints,
    medium: PropertyConstraints,
    high: PropertyConstraints,
) -> dict[str, PropertyConstraints]:
    """Return a constraint per preset."""
    return {"away": away, "low": low, "medium": medium, "high": high}


def test_flow_limits_keep_the_presets_in_order() -> None:
    """Test that each preset is limited by its neighbours and its own constraints."""
    state = flow_state(
        constraints(
            PropertyConstraints(90, 90, 125, 5),
            PropertyConstraints(125, 90, 200, 5),
            PropertyConstraints(200, 90, 480, 5),
            PropertyConstraints(300, 200, 480, 5),
        )
    )

    assert state.values == {"away": 90, "low": 125, "medium": 200, "high": 300}
    assert state.limits == {
        "away": (90, 125),
        "low": (90, 200),
        "medium": (125, 300),
        "high": (200, 480),
    }
    assert state.steps == {"away": 5, "low": 5, "medium": 5, "high": 5}


def test_flow_limits_reject_an_impossible_order() -> None:
    """Test that a unit that reports values outside the order disables the controls instead of guessing."""
    with pytest.raises(ValueError):
        flow_state(
            constraints(
                PropertyConstraints(90, 90, 125, 5),
                PropertyConstraints(125, 90, 200, 5),
                PropertyConstraints(90, 90, 480, 5),
                PropertyConstraints(300, 200, 480, 5),
            )
        )


def test_flow_limits_reject_an_invalid_step() -> None:
    """Test that a missing step is treated as a broken read."""
    with pytest.raises(ValueError):
        flow_state(
            constraints(
                PropertyConstraints(90, 90, 125, 0),
                PropertyConstraints(125, 90, 200, 5),
                PropertyConstraints(200, 90, 480, 5),
                PropertyConstraints(300, 200, 480, 5),
            )
        )
