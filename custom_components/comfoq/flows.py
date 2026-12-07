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


@dataclass(frozen=True)
class FlowState:
    """The four flow values, and the limits each may be set to without breaking their order."""

    values: dict[str, int]
    limits: dict[str, tuple[int, int]]
    step: int


def flow_state(values: dict[str, int], minimum: int, maximum: int, step: int) -> FlowState:
    """Return the flow values and the limits that keep Away <= Low <= Medium <= High."""
    clamped = {slot: max(minimum, min(maximum, values[slot])) for slot in FLOW_SLOTS}
    limits = {
        "away": (minimum, clamped["low"]),
        "low": (clamped["away"], clamped["medium"]),
        "medium": (clamped["low"], clamped["high"]),
        "high": (clamped["medium"], maximum),
    }
    # A unit that reports values out of order leaves no room for one of them; fall back to the full range for that slot.
    for slot, (low, high) in limits.items():
        if low > high:
            limits[slot] = (minimum, maximum)
    return FlowState(values=clamped, limits=limits, step=max(1, step))
