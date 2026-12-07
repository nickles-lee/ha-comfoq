"""Number entities for the ComfoQ integration."""

from __future__ import annotations

import logging
import math
import struct
from dataclasses import dataclass

from aiocomfoconnect.const import VentilationMode
from aiocomfoconnect.exceptions import AioComfoConnectError
from aiocomfoconnect.properties import (
    PROPERTY_PROFILE_TEMPERATURE_COOL,
    PROPERTY_PROFILE_TEMPERATURE_NORMAL,
    PROPERTY_PROFILE_TEMPERATURE_WARM,
    PROPERTY_RMOT_COOLING_THRESHOLD,
    PROPERTY_RMOT_HEATING_THRESHOLD,
    Property,
)
from aiocomfoconnect.sensors import SENSOR_PRESET_TIMERS, SENSORS
from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberEntityDescription, NumberMode
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import (
    SIGNAL_COMFOCONNECT_FLOWS_CHANGED,
    SIGNAL_COMFOCONNECT_UPDATE_RECEIVED,
    ComfoConnectBridge,
    ComfoConnectConfigEntry,
)
from .const import (
    CONF_ADAPTIVE_AIRFLOW,
    CONF_ADAPTIVE_KEEP_MANUAL,
    CONF_ADAPTIVE_LAST,
    CONF_ADAPTIVE_ORIGINAL,
    CONF_ADAPTIVE_SLOT,
    DEFAULT_ADAPTIVE_SLOT,
    DOMAIN,
)
from .entity import ComfoConnectEntity
from .flows import ADAPTIVE_SLOTS, FLOW_PROPERTIES, FLOW_SLOTS, FLOW_SPEEDS
from .properties import PROPERTY_UNBALANCE

_LOGGER = logging.getLogger(__name__)

# One at a time: these entities poll or send commands, and the bridge doesn't like many requests at once.
PARALLEL_UPDATES = 1


@dataclass
class ComfoConnectNumberRequiredKeysMixin:
    """Mixin for required number keys."""

    property: Property


@dataclass
class ComfoConnectNumberEntityDescription(NumberEntityDescription, ComfoConnectNumberRequiredKeysMixin):
    """Describe a ComfoQ numeric setting."""


@dataclass
class ComfoConnectFlowNumberEntityDescription(ComfoConnectNumberEntityDescription):
    """Describe one of the four commissioned airflow presets."""

    slot: str = ""


NUMBER_TYPES = (
    ComfoConnectNumberEntityDescription(
        key="rmot_heating",
        translation_key="rmot_heating",
        device_class=NumberDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        mode=NumberMode.BOX,
        property=PROPERTY_RMOT_HEATING_THRESHOLD,
        entity_registry_enabled_default=False,
    ),
    ComfoConnectNumberEntityDescription(
        key="rmot_cooling",
        translation_key="rmot_cooling",
        device_class=NumberDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        mode=NumberMode.BOX,
        property=PROPERTY_RMOT_COOLING_THRESHOLD,
        entity_registry_enabled_default=False,
    ),
    # The profile temperatures are only used in the fixed temperature profile mode. The unit also stores them in adaptive mode.
    ComfoConnectNumberEntityDescription(
        key="profile_temperature_warm",
        translation_key="profile_temperature_warm",
        device_class=NumberDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        mode=NumberMode.BOX,
        property=PROPERTY_PROFILE_TEMPERATURE_WARM,
        entity_registry_enabled_default=True,
    ),
    ComfoConnectNumberEntityDescription(
        key="profile_temperature_normal",
        translation_key="profile_temperature_normal",
        device_class=NumberDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        mode=NumberMode.BOX,
        property=PROPERTY_PROFILE_TEMPERATURE_NORMAL,
        entity_registry_enabled_default=True,
    ),
    ComfoConnectNumberEntityDescription(
        key="profile_temperature_cool",
        translation_key="profile_temperature_cool",
        device_class=NumberDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        mode=NumberMode.BOX,
        property=PROPERTY_PROFILE_TEMPERATURE_COOL,
        entity_registry_enabled_default=True,
    ),
    ComfoConnectNumberEntityDescription(
        key="unbalance",
        translation_key="unbalance",
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.BOX,
        property=PROPERTY_UNBALANCE,
        entity_registry_enabled_default=False,
    ),
)

FLOW_NUMBER_TYPES = tuple(
    ComfoConnectFlowNumberEntityDescription(
        key=f"flow_{slot}",
        translation_key=f"flow_{slot}",
        device_class=NumberDeviceClass.VOLUME_FLOW_RATE,
        mode=NumberMode.BOX,
        property=FLOW_PROPERTIES[slot],
        slot=slot,
        entity_registry_enabled_default=False,
    )
    for slot in FLOW_SLOTS
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ComfoConnectConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the ComfoQ numbers."""
    ccb = config_entry.runtime_data
    numbers: list[NumberEntity] = [ComfoConnectNumber(ccb, description) for description in NUMBER_TYPES]
    numbers += [ComfoConnectFlowNumber(ccb, description) for description in FLOW_NUMBER_TYPES]
    if config_entry.options.get(CONF_ADAPTIVE_AIRFLOW, False):
        slot = config_entry.options.get(CONF_ADAPTIVE_SLOT, DEFAULT_ADAPTIVE_SLOT)
        if slot in ADAPTIVE_SLOTS:
            numbers.append(ComfoConnectAdaptiveAirflowNumber(ccb, config_entry, slot))
    async_add_entities(numbers, True)


class ComfoConnectNumber(ComfoConnectEntity, NumberEntity):
    """Representation of a ComfoQ numeric setting."""

    _attr_entity_category = EntityCategory.CONFIG
    entity_description: ComfoConnectNumberEntityDescription

    def __init__(self, ccb: ComfoConnectBridge, description: ComfoConnectNumberEntityDescription) -> None:
        """Initialize the number."""
        super().__init__(ccb)
        self.entity_description = description
        self._attr_unique_id = f"{ccb.uuid}-{description.key}"
        # Unavailable until the first poll has read the value and its limits.
        self._attr_available = False

    @callback
    def _handle_availability(self, available: bool) -> None:
        """Wait for a fresh poll when the bridge recovers."""
        if not available:
            self._attr_available = False
            self.async_write_ha_state()
        else:
            self.async_schedule_update_ha_state(True)

    async def async_update(self) -> None:
        """Read the value and its device-specific limits."""
        if not self._ccb.is_available:
            self._attr_available = False
            return
        try:
            # One request returns the value together with the range and step size the unit accepts.
            constraints = await self._ccb.get_property_constraints(self.entity_description.property)
            if constraints.minimum > constraints.maximum or constraints.step <= 0:
                raise ValueError("Invalid property limits")
        except (AioComfoConnectError, ValueError, struct.error) as err:
            self._attr_available = False
            _LOGGER.warning("Could not update %s: %s", self.entity_id, err)
            return
        self._attr_native_value = constraints.value
        self._attr_native_min_value = constraints.minimum
        self._attr_native_max_value = constraints.maximum
        self._attr_native_step = constraints.step
        self._attr_available = self._ccb.is_available

    async def async_set_native_value(self, value: float) -> None:
        """Write the value, after checking it against the unit's current limits."""
        if not math.isfinite(value):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="invalid_value", translation_placeholders={"entity": self.name})

        async with self._ccb.command_lock:
            try:
                constraints = await self._ccb.get_property_constraints(self.entity_description.property)
            except (AioComfoConnectError, ValueError) as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="set_failed",
                    translation_placeholders={"entity": self.name, "error": str(err)},
                ) from err

            target = value
            if target < constraints.minimum or target > constraints.maximum:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="value_out_of_range",
                    translation_placeholders={
                        "entity": self.name,
                        "min": str(constraints.minimum),
                        "max": str(constraints.maximum),
                    },
                )
            try:
                await self._ccb.set_property(self.entity_description.property, target)
            except AioComfoConnectError as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="set_failed",
                    translation_placeholders={"entity": self.name, "error": str(err)},
                ) from err
        self.async_schedule_update_ha_state(True)


class ComfoConnectFlowNumber(ComfoConnectNumber):
    """One of the four commissioned airflow presets, limited by the neighbouring presets."""

    entity_description: ComfoConnectFlowNumberEntityDescription

    def __init__(self, ccb: ComfoConnectBridge, description: ComfoConnectFlowNumberEntityDescription) -> None:
        """Initialize the flow number with the unit's airflow unit."""
        super().__init__(ccb, description)
        self._set_unit()

    @property
    def slot(self) -> str:
        """Return the preset this number sets."""
        return self.entity_description.slot

    def _set_unit(self) -> None:
        """Show the airflow unit the unit is set to, and drop a cached unit when it changed."""
        unit = self._ccb.airflow_unit
        unit_str = str(unit) if unit is not None else None
        if getattr(self, "_attr_native_unit_of_measurement", None) != unit_str:
            self._attr_native_unit_of_measurement = unit_str
            self.__dict__.pop("native_unit_of_measurement", None)

    async def async_added_to_hass(self) -> None:
        """Also refresh when another preset changes the limits of this one."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_COMFOCONNECT_FLOWS_CHANGED.format(self._ccb.uuid),
                self._handle_flows_changed,
            )
        )

    @callback
    def _handle_flows_changed(self) -> None:
        """Read the new values and limits after a preset changed."""
        self.async_schedule_update_ha_state(True)

    async def async_update(self) -> None:
        """Read the four presets and this one's ordering limits."""
        if not self._ccb.is_available or self._ccb.airflow_unit is None:
            self._attr_available = False
            return
        try:
            state = await self._ccb.async_get_flow_state()
        except (AioComfoConnectError, ValueError, struct.error) as err:
            self._attr_available = False
            _LOGGER.warning("Could not update %s: %s", self.entity_id, err)
            return
        low, high = state.limits[self.slot]
        self._attr_native_value = state.values[self.slot]
        self._attr_native_min_value = low
        self._attr_native_max_value = high
        self._attr_native_step = state.steps[self.slot]
        self._set_unit()
        self._attr_available = self._ccb.is_available

    async def async_set_native_value(self, value: float) -> None:
        """Write the preset, within the limits that keep the presets in order."""
        if not math.isfinite(value):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="invalid_value", translation_placeholders={"entity": self.name})
        if self._ccb.airflow_unit is None:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="airflow_unit_unknown")

        async with self._ccb.command_lock:
            try:
                state = await self._ccb.async_get_flow_state(refresh=True)
            except (AioComfoConnectError, ValueError, struct.error) as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="set_failed",
                    translation_placeholders={"entity": self.name, "error": str(err)},
                ) from err

            low, high = state.limits[self.slot]
            step = state.steps[self.slot]
            target = round(value / step) * step
            if target < low or target > high:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="flow_out_of_range",
                    translation_placeholders={"entity": self.name, "min": str(low), "max": str(high)},
                )

            try:
                await self._ccb.set_property(FLOW_PROPERTIES[self.slot], int(target))
            except AioComfoConnectError as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="set_failed",
                    translation_placeholders={"entity": self.name, "error": str(err)},
                ) from err
            self._ccb.invalidate_flow_state()
        self.async_schedule_update_ha_state(True)


class ComfoConnectAdaptiveAirflowNumber(ComfoConnectEntity, NumberEntity):
    """A target airflow that writes and activates one of the two non-critical flow presets."""

    _attr_device_class = NumberDeviceClass.VOLUME_FLOW_RATE
    _attr_mode = NumberMode.SLIDER
    _attr_translation_key = "adaptive_airflow"

    def __init__(self, ccb: ComfoConnectBridge, entry: ComfoConnectConfigEntry, slot: str) -> None:
        """Initialize the adaptive airflow number on the chosen slot."""
        super().__init__(ccb)
        self._entry = entry
        self._slot = slot
        self._attr_unique_id = f"{ccb.uuid}-adaptive_airflow"
        self._attr_native_unit_of_measurement = str(ccb.airflow_unit) if ccb.airflow_unit is not None else None
        self._attr_available = False

    def _set_unit(self) -> None:
        """Show the airflow unit the unit is set to, and drop a cached unit when it changed."""
        unit = self._ccb.airflow_unit
        unit_str = str(unit) if unit is not None else None
        if getattr(self, "_attr_native_unit_of_measurement", None) != unit_str:
            self._attr_native_unit_of_measurement = unit_str
            self.__dict__.pop("native_unit_of_measurement", None)

    @callback
    def _handle_availability(self, available: bool) -> None:
        """Re-read away and the slot before showing the control again."""
        if not available:
            self._attr_available = False
            self.async_write_ha_state()
        else:
            self.async_schedule_update_ha_state(True)

    async def async_added_to_hass(self) -> None:
        """Refresh when the away timer starts or ends, and when another preset changes the limits."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_COMFOCONNECT_FLOWS_CHANGED.format(self._ccb.uuid),
                self._handle_refresh,
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_COMFOCONNECT_UPDATE_RECEIVED.format(self._ccb.uuid, SENSOR_PRESET_TIMERS),
                self._handle_refresh,
            )
        )
        await self._ccb.register_sensor(SENSORS[SENSOR_PRESET_TIMERS])

    @callback
    def _handle_refresh(self, *_args) -> None:
        """Read the value and availability again."""
        self.async_schedule_update_ha_state(True)

    async def async_update(self) -> None:
        """Read the slot value, its limits, and whether away mode currently blocks direct control."""
        if not self._ccb.is_available or self._ccb.airflow_unit is None:
            self._attr_available = False
            return
        try:
            state = await self._ccb.async_get_flow_state()
            away = await self._ccb.get_away()
        except (AioComfoConnectError, ValueError, struct.error) as err:
            self._attr_available = False
            _LOGGER.warning("Could not update %s: %s", self.entity_id, err)
            return
        low, high = state.limits[self._slot]
        self._attr_native_value = state.values[self._slot]
        self._attr_native_min_value = low
        self._attr_native_max_value = high
        self._attr_native_step = state.steps[self._slot]
        self._set_unit()
        self._attr_extra_state_attributes = {
            "slot": self._slot,
            "original_value": self._entry.options.get(CONF_ADAPTIVE_ORIGINAL),
            "keep_manual_mode": self._entry.options.get(CONF_ADAPTIVE_KEEP_MANUAL, True),
        }
        self._attr_available = self._ccb.is_available and not away

    def _is_retired(self) -> bool:
        """Return whether this entity is no longer the current adaptive control."""
        return (
            self._ccb.adaptive_transition
            or self._entry.runtime_data is not self._ccb
            or not self._entry.options.get(CONF_ADAPTIVE_AIRFLOW, False)
            or self._entry.options.get(CONF_ADAPTIVE_SLOT, DEFAULT_ADAPTIVE_SLOT) != self._slot
        )

    async def async_set_native_value(self, value: float) -> None:
        """Write the slot, then activate it, optionally in manual mode so it is not a temporary override."""
        if not math.isfinite(value):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="invalid_value", translation_placeholders={"entity": self.name})
        if self._is_retired():
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="adaptive_disabled")
        if self._ccb.airflow_unit is None:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="airflow_unit_unknown")

        wrote = False
        async with self._ccb.command_lock:
            try:
                if await self._ccb.get_away():
                    raise HomeAssistantError(translation_domain=DOMAIN, translation_key="adaptive_away_active")
                state = await self._ccb.async_get_flow_state(refresh=True)
            except (AioComfoConnectError, ValueError, struct.error) as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="set_failed",
                    translation_placeholders={"entity": self.name, "error": str(err)},
                ) from err

            low, high = state.limits[self._slot]
            step = state.steps[self._slot]
            target = round(value / step) * step
            if target < low or target > high:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="flow_out_of_range",
                    translation_placeholders={"entity": self.name, "min": str(low), "max": str(high)},
                )

            try:
                await self._ccb.set_property(FLOW_PROPERTIES[self._slot], int(target))
                wrote = True
                if self._entry.options.get(CONF_ADAPTIVE_KEEP_MANUAL, True):
                    await self._ccb.set_mode(VentilationMode.MANUAL)
                # Away can be started by the official app between our check and the activation; it wins.
                if await self._ccb.get_away():
                    self._ccb.invalidate_flow_state()
                    self.async_schedule_update_ha_state(True)
                    raise HomeAssistantError(translation_domain=DOMAIN, translation_key="adaptive_partial_away")
                await self._ccb.set_speed(FLOW_SPEEDS[self._slot])
                self.hass.config_entries.async_update_entry(
                    self._entry,
                    options={**self._entry.options, CONF_ADAPTIVE_LAST: int(target)},
                )
            except AioComfoConnectError as err:
                self._ccb.invalidate_flow_state()
                self.async_schedule_update_ha_state(True)
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="adaptive_partial_failed" if wrote else "set_failed",
                    translation_placeholders={"entity": self.name, "error": str(err)},
                ) from err
            self._ccb.invalidate_flow_state()
        self.async_schedule_update_ha_state(True)
