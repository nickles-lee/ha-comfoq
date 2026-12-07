"""The four commissioned airflow presets and their ordering."""

from __future__ import annotations

from dataclasses import dataclass

from aiocomfoconnect.const import VentilationSpeed
from aiocomfoconnect.properties import (
    PROPERTY_FLOW_AWAY,
    PROPERTY_FLOW_HIGH,
    PROPERTY_FLOW_LOW,
    PROPERTY_FLOW_MEDIUM,
    Property,
    PropertyConstraints,
)

FLOW_SLOTS = ("away", "low", "medium", "high")

FLOW_PROPERTIES: dict[str, Property] = {
    "away": PROPERTY_FLOW_AWAY,
    "low": PROPERTY_FLOW_LOW,
    "medium": PROPERTY_FLOW_MEDIUM,
    "high": PROPERTY_FLOW_HIGH,
}

FLOW_SPEEDS: dict[str, str] = {
    "away": VentilationSpeed.AWAY,
    "low": VentilationSpeed.LOW,
    "medium": VentilationSpeed.MEDIUM,
    "high": VentilationSpeed.HIGH,
}

# The slots that adaptive airflow may use. High is the unit's boost, passive temperature and humidity protection level;
# Away is the away mode. Repurposing either would break those functions.
ADAPTIVE_SLOTS = ("low", "medium")

FLOW_NEIGHBOURS = {
    "away": (None, "low"),
    "low": ("away", "medium"),
    "medium": ("low", "high"),
    "high": ("medium", None),
}


@dataclass(frozen=True)
class FlowState:
    """The four flow values, the limits each may be set to, and the unit's step for each."""

    values: dict[str, int]
    limits: dict[str, tuple[int, int]]
    steps: dict[str, int]


def flow_state(constraints: dict[str, PropertyConstraints]) -> FlowState:
    """
    Return the flow values and the limits that keep Away <= Low <= Medium <= High.

    The unit reports a range for each preset, but the ranges of the neighbours are authoritative too. A value that
    violates either range makes the whole state unusable: it is better to disable the controls than to write a value
    the unit will reject or that breaks its commissioning order.
    """
    values: dict[str, int] = {}
    steps: dict[str, int] = {}
    for slot in FLOW_SLOTS:
        constraint = constraints[slot]
        if constraint.step <= 0:
            raise ValueError(f"Invalid step for {slot}: {constraint.step}")
        values[slot] = int(constraint.value)
        steps[slot] = int(constraint.step)

    limits: dict[str, tuple[int, int]] = {}
    for slot in FLOW_SLOTS:
        previous, following = FLOW_NEIGHBOURS[slot]
        constraint = constraints[slot]
        low = int(constraint.minimum)
        high = int(constraint.maximum)
        if previous is not None:
            low = max(low, values[previous])
        if following is not None:
            high = min(high, values[following])
        if low > high:
            raise ValueError(f"No valid range for {slot}: {low}..{high}")
        if not low <= values[slot] <= high:
            raise ValueError(f"The unit reports {slot}={values[slot]} outside {low}..{high}")
        limits[slot] = (low, high)

    return FlowState(values=values, limits=limits, steps=steps)
