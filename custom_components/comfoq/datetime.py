"""Datetime entities for the ComfoQ integration."""

from __future__ import annotations

import logging
import struct
from datetime import UTC, datetime, timedelta

from aiocomfoconnect.const import SCHEDULE_PRESET, TIMER_AWAY
from aiocomfoconnect.exceptions import AioComfoConnectError
from aiocomfoconnect.sensors import SENSOR_PRESET_TIMERS, SENSORS
from homeassistant.components.datetime import DateTimeEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import (
    MAX_TIMER_DURATION,
    SIGNAL_COMFOCONNECT_UPDATE_RECEIVED,
    ComfoConnectBridge,
    ComfoConnectConfigEntry,
)
from .const import DOMAIN
from .entity import ComfoConnectEntity

_LOGGER = logging.getLogger(__name__)

# One at a time: these entities poll or send commands, and the bridge doesn't like many requests at once.
PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ComfoConnectConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the ComfoQ datetime entities."""
    ccb = config_entry.runtime_data
    async_add_entities([ComfoConnectAwayUntil(ccb)], True)


class ComfoConnectAwayUntil(ComfoConnectEntity, DateTimeEntity):
    """The end of away mode, as an absolute datetime."""

    _attr_translation_key = "away_until"

    def __init__(self, ccb: ComfoConnectBridge) -> None:
        """Initialize the away-until datetime."""
        super().__init__(ccb)
        self._attr_unique_id = f"{ccb.uuid}-away_until"

    async def async_added_to_hass(self) -> None:
        """Refresh as soon as the unit pushes a changed away timer."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_COMFOCONNECT_UPDATE_RECEIVED.format(self._ccb.uuid, SENSOR_PRESET_TIMERS),
                self._handle_timer_update,
            )
        )
        await self._ccb.register_sensor(SENSORS[SENSOR_PRESET_TIMERS])

    @callback
    def _handle_timer_update(self, _value) -> None:
        """Read the end of the away timer again."""
        self.async_schedule_update_ha_state(True)

    @callback
    def _handle_availability(self, available: bool) -> None:
        """Drop the old end while the bridge reconnects, and read it again when it is back."""
        if not available:
            self._attr_available = False
            self._attr_native_value = None
            self.async_write_ha_state()
        else:
            self.async_schedule_update_ha_state(True)

    async def async_update(self) -> None:
        """Read the away timer and show when it ends, if it has an end."""
        if not self._ccb.is_available:
            self._attr_available = False
            return
        try:
            timer = await self._ccb.get_timer(SCHEDULE_PRESET, TIMER_AWAY)
        except (AioComfoConnectError, ValueError, struct.error) as err:
            self._attr_available = False
            self._attr_native_value = None
            _LOGGER.warning("Could not update %s: %s", self.entity_id, err)
            return
        self._attr_native_value = dt_util.utcnow() + timedelta(seconds=timer.remaining) if timer.active and timer.remaining > 0 else None
        self._attr_available = True

    async def async_set_value(self, value: datetime | None) -> None:
        """Start away until the given time, or cancel it."""
        if value is None:
            await self._async_cancel_away()
            return

        timezone = value.tzinfo or dt_util.DEFAULT_TIME_ZONE
        wall_time = value.replace(tzinfo=None)
        round_trip = wall_time.replace(tzinfo=timezone).astimezone(UTC).astimezone(timezone)
        if round_trip.replace(tzinfo=None) != wall_time:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="away_until_invalid")
        value = wall_time.replace(tzinfo=timezone)
        remaining = int((value - dt_util.utcnow()).total_seconds())
        if remaining <= 0:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="away_until_in_past")
        if remaining > int(MAX_TIMER_DURATION.total_seconds()):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="away_until_too_far")

        try:
            async with self._ccb.command_lock:
                await self._ccb.set_away(True, remaining)
        except AioComfoConnectError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="set_failed", translation_placeholders={"entity": self.name, "error": str(err)}
            ) from err
        self._attr_native_value = value
        self.async_write_ha_state()

    async def async_set_away(
        self,
        until: datetime | None = None,
        duration: timedelta | None = None,
        enabled: bool = True,
    ) -> None:
        """Handle the set_away action: cancel, use an absolute time, or use a duration."""
        if not enabled:
            await self._async_cancel_away()
            return
        if until is not None:
            await self.async_set_value(until)
            return
        if duration is not None:
            try:
                async with self._ccb.command_lock:
                    await self._ccb.set_away(True, int(duration.total_seconds()))
            except AioComfoConnectError as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="set_failed", translation_placeholders={"entity": self.name, "error": str(err)}
                ) from err
            self.async_schedule_update_ha_state(True)
            return
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="away_until_required")

    async def _async_cancel_away(self) -> None:
        """Cancel away mode and show that it has no end."""
        try:
            async with self._ccb.command_lock:
                await self._ccb.set_away(False)
        except AioComfoConnectError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="set_failed", translation_placeholders={"entity": self.name, "error": str(err)}
            ) from err
        self._attr_native_value = None
        self.async_write_ha_state()
