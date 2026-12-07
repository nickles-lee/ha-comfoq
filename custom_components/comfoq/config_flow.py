"""Config flow for the ComfoConnect integration."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import aiocomfoconnect
import voluptuous as vol
from aiocomfoconnect import Bridge
from aiocomfoconnect.exceptions import AioComfoConnectError, ComfoConnectNotAllowed
from homeassistant import config_entries
from homeassistant.components import network
from homeassistant.config_entries import ConfigFlowResult, OptionsFlowWithReload
from homeassistant.const import CONF_HOST, CONF_PIN
from homeassistant.helpers.selector import SelectOptionDict, SelectSelector, SelectSelectorConfig, SelectSelectorMode
from homeassistant.helpers.typing import ConfigType
from homeassistant.util.uuid import random_uuid_hex

from .const import (
    CONF_ADAPTIVE_AIRFLOW,
    CONF_ADAPTIVE_KEEP_MANUAL,
    CONF_ADAPTIVE_LAST,
    CONF_ADAPTIVE_ORIGINAL,
    CONF_ADAPTIVE_ORIGINAL_UNIT,
    CONF_ADAPTIVE_SLOT,
    CONF_LOCAL_UUID,
    CONF_MODEL_OVERRIDE,
    CONF_UUID,
    DEFAULT_ADAPTIVE_SLOT,
    DOMAIN,
)
from .flows import ADAPTIVE_SLOTS, FLOW_PROPERTIES

DEFAULT_PIN = "0000"
COMFOCONNECT_MANUAL_BRIDGE_ID = "manual"
_LOGGER = logging.getLogger(__name__)


class ComfoConnectConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a ComfoConnect config flow."""

    VERSION = 1

    @staticmethod
    def async_get_options_flow(config_entry: config_entries.ConfigEntry) -> OptionsFlowWithReload:
        """Return the options flow."""
        return ComfoConnectOptionsFlow()

    def __init__(self) -> None:
        """Initialize the ComfoConnect config flow."""
        self.bridge: Bridge | None = None
        self.local_uuid: str | None = None
        self.discovered_bridges: dict[str, Bridge] | None = None

    async def async_step_import(self, import_config: ConfigType | None) -> ConfigFlowResult:
        """Import a config entry from configuration.yaml."""
        self.local_uuid = import_config.get("token")
        # Without a form to return to, an import that can't reach the bridge aborts in the manual step.
        return await self.async_step_manual({CONF_HOST: import_config[CONF_HOST]})

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Register again on a bridge that doesn't know us anymore, with the UUID we already use."""
        self.bridge = Bridge(entry_data[CONF_HOST], entry_data[CONF_UUID])
        self.local_uuid = entry_data[CONF_LOCAL_UUID]
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask to register again, and do so when confirmed."""
        errors = {}
        if user_input is not None:
            try:
                return await self._register()
            except AioComfoConnectError:
                errors = {"base": "cannot_connect"}
            except Exception:
                _LOGGER.exception("Unexpected error while registering on the bridge")
                errors = {"base": "unknown"}

        return self.async_show_form(step_id="reauth_confirm", errors=errors, description_placeholders={CONF_HOST: self.bridge.host})

    async def async_step_user(self, user_input: ConfigType | None = None) -> ConfigFlowResult:
        """Handle a flow initiated by the user."""
        errors = {}
        if user_input is not None:
            # User has chosen to manually enter a bridge
            if user_input[CONF_UUID] == COMFOCONNECT_MANUAL_BRIDGE_ID:
                return await self.async_step_manual()

            # User has selected a discovered bridge
            if user_input[CONF_UUID] is not None:
                self.bridge = self.discovered_bridges[user_input[CONF_UUID]]

                # Don't allow to configure the same bridge twice
                await self.async_set_unique_id(self.bridge.uuid, raise_on_progress=False)
                self._abort_if_unique_id_configured()

                try:
                    return await self._register()
                except AioComfoConnectError:
                    errors = {"base": "cannot_connect"}
                except Exception:
                    _LOGGER.exception("Unexpected error while registering on the bridge")
                    errors = {"base": "unknown"}

        # Find bridges on the networks that Home Assistant is configured to use, and filter out the ones we already have configured
        broadcast_addresses = await network.async_get_ipv4_broadcast_addresses(self.hass)
        bridges = await aiocomfoconnect.discover_bridges(broadcast_addresses=broadcast_addresses)
        self.discovered_bridges = {bridge.uuid: bridge for bridge in bridges if bridge.uuid not in self._async_current_ids(False)}

        # Show the bridge selection form
        return self.async_show_form(
            step_id="user",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_UUID): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                *(SelectOptionDict(value=bridge.uuid, label=bridge.host) for bridge in self.discovered_bridges.values()),
                                # Translated through the selector's translation key.
                                SelectOptionDict(value=COMFOCONNECT_MANUAL_BRIDGE_ID, label=COMFOCONNECT_MANUAL_BRIDGE_ID),
                            ],
                            mode=SelectSelectorMode.LIST,
                            translation_key="bridge",
                        )
                    )
                }
            ),
        )

    async def async_step_manual(self, user_input: ConfigType | None = None) -> ConfigFlowResult:
        """Handle manual bridge setup."""
        errors = {}
        if user_input is not None and user_input[CONF_HOST] is not None:
            # We need to discover the bridge to get its UUID
            bridges = await aiocomfoconnect.discover_bridges(user_input[CONF_HOST])
            if len(bridges) == 0:
                # Could not discover the bridge
                errors = {"base": "invalid_host"}
            else:
                self.bridge = bridges[0]
                # Don't allow to configure the same bridge twice
                await self.async_set_unique_id(self.bridge.uuid, raise_on_progress=False)
                self._abort_if_unique_id_configured()

                try:
                    return await self._register()
                except AioComfoConnectError:
                    errors = {"base": "cannot_connect"}
                except Exception:
                    _LOGGER.exception("Unexpected error while registering on the bridge")
                    errors = {"base": "unknown"}
                if self.source == config_entries.SOURCE_IMPORT:
                    return self.async_abort(reason=errors["base"])

        return self.async_show_form(
            step_id="manual",
            errors=errors,
            data_schema=self.add_suggested_values_to_schema(vol.Schema({vol.Required(CONF_HOST): str}), user_input),
        )

    async def _register(self, pin: int | None = None) -> ConfigFlowResult:
        """Register on the bridge, raising AioComfoConnectError so the calling step can show its own error."""

        if self.local_uuid is None:
            # Generate our own UUID if non is provided
            self.local_uuid = random_uuid_hex()

        try:
            # LAN C reserves one byte of its 32-byte name buffer for the terminator.
            device_name = f"Home Assistant ({self.hass.config.location_name})"
            device_name = device_name.encode("utf-8")[:31].decode("utf-8", errors="ignore")
            # This connects to the bridge, registers us and starts a session.
            await self.bridge.register(
                self.local_uuid,
                device_name,
                pin or DEFAULT_PIN,
            )

        except ComfoConnectNotAllowed:
            # We are not registered yet and the bridge refused the PIN. Ask the user for a new PIN.
            errors = {"base": "invalid_pin"} if pin is not None else {}
            return await self.async_step_enter_pin({}, errors)

        finally:
            # Disconnect
            await self.bridge.disconnect()

        if self.source == config_entries.SOURCE_REAUTH:
            return self.async_update_reload_and_abort(self._get_reauth_entry())

        return self.async_create_entry(
            title=self.bridge.host,
            data={
                CONF_HOST: self.bridge.host,
                CONF_UUID: self.bridge.uuid,
                CONF_LOCAL_UUID: self.local_uuid,
            },
        )

    async def async_step_enter_pin(
        self,
        user_input: dict[str, Any] | None = None,
        errors: dict[str, str] | None = None,
    ) -> ConfigFlowResult:
        """Handle the PIN entry step."""
        if user_input and CONF_PIN in user_input:
            try:
                return await self._register(user_input[CONF_PIN])
            except AioComfoConnectError:
                errors = {"base": "cannot_connect"}
            except Exception:
                _LOGGER.exception("Unexpected error while registering on the bridge")
                errors = {"base": "unknown"}

        return self.async_show_form(
            step_id="enter_pin",
            errors=errors or {},
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PIN): vol.All(
                        vol.Coerce(int),
                        vol.Range(min=0, max=9999, msg="A PIN must be between 0000 and 9999"),
                    )
                }
            ),
        )


class ComfoConnectOptionsFlow(OptionsFlowWithReload):
    """Configure the unit model and the optional adaptive airflow mode."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the options, and apply them when submitted."""
        errors: dict[str, str] = {}
        options = self.config_entry.options
        bridge = getattr(self.config_entry, "runtime_data", None)
        if bridge is None:
            errors["base"] = "cannot_connect"

        if user_input is not None and not errors:
            enabled = user_input[CONF_ADAPTIVE_AIRFLOW]
            slot = user_input[CONF_ADAPTIVE_SLOT]
            keep_manual = user_input[CONF_ADAPTIVE_KEEP_MANUAL]
            model_override = user_input.get(CONF_MODEL_OVERRIDE, "").strip()

            current_enabled = options.get(CONF_ADAPTIVE_AIRFLOW, False)
            current_slot = options.get(CONF_ADAPTIVE_SLOT, DEFAULT_ADAPTIVE_SLOT)
            current_original = options.get(CONF_ADAPTIVE_ORIGINAL)
            current_original_unit = options.get(CONF_ADAPTIVE_ORIGINAL_UNIT)
            current_last = options.get(CONF_ADAPTIVE_LAST)
            original = current_original
            original_unit = current_original_unit

            if slot not in ADAPTIVE_SLOTS:
                errors["base"] = "invalid_adaptive_slot"

            if not errors:
                success = False
                async with bridge.command_lock:
                    bridge.adaptive_transition = True
                    try:
                        # Read everything before writing: the new baseline must be captured before the old slot is
                        # restored, and a restore must be checked against the limits the unit has now.
                        state = await bridge.async_get_flow_state(refresh=True)

                        if enabled and not current_enabled:
                            if bridge.airflow_unit_code is None:
                                errors["base"] = "airflow_unit_unknown"
                            else:
                                original = state.values[slot]
                                original_unit = bridge.airflow_unit_code
                        elif enabled and current_enabled and slot != current_slot:
                            if bridge.airflow_unit_code is None:
                                errors["base"] = "airflow_unit_unknown"
                            elif current_original_unit is not None and current_original_unit != bridge.airflow_unit_code:
                                errors["base"] = "unit_changed"
                            elif current_original is not None:
                                low, high = state.limits[current_slot]
                                if not low <= current_original <= high:
                                    errors["base"] = "restore_conflict"
                                elif (
                                    current_last is not None
                                    and state.values[current_slot] != current_last
                                    and state.values[current_slot] != current_original
                                ):
                                    errors["base"] = "external_change"
                                else:
                                    await bridge.set_property(FLOW_PROPERTIES[current_slot], int(current_original))
                                    check = await bridge.get_property_constraints(FLOW_PROPERTIES[current_slot])
                                    if int(check.value) != int(current_original):
                                        errors["base"] = "restore_failed"
                            if not errors:
                                original = state.values[slot]
                                original_unit = bridge.airflow_unit_code
                        elif not enabled and current_enabled:
                            if bridge.airflow_unit_code is None:
                                errors["base"] = "airflow_unit_unknown"
                            elif current_original_unit is not None and current_original_unit != bridge.airflow_unit_code:
                                errors["base"] = "unit_changed"
                            elif current_original is not None:
                                low, high = state.limits[current_slot]
                                if not low <= current_original <= high:
                                    errors["base"] = "restore_conflict"
                                elif (
                                    current_last is not None
                                    and state.values[current_slot] != current_last
                                    and state.values[current_slot] != current_original
                                ):
                                    errors["base"] = "external_change"
                                else:
                                    await bridge.set_property(FLOW_PROPERTIES[current_slot], int(current_original))
                                    check = await bridge.get_property_constraints(FLOW_PROPERTIES[current_slot])
                                    if int(check.value) != int(current_original):
                                        errors["base"] = "restore_failed"
                            if not errors:
                                original = None
                                original_unit = None
                        elif enabled and current_enabled:
                            # Keep the baseline when only the model or the manual-mode option changes.
                            pass
                        else:
                            original = None
                            original_unit = None
                        success = not errors
                    except (AioComfoConnectError, ValueError) as err:
                        errors["base"] = "cannot_connect"
                        _LOGGER.warning("Could not change the adaptive airflow setting: %s", err)
                    except Exception:
                        _LOGGER.exception("Unexpected error while changing the adaptive airflow setting")
                        errors["base"] = "unknown"
                    finally:
                        if not success:
                            bridge.adaptive_transition = False

                if success:
                    new_options = {
                        **options,
                        CONF_ADAPTIVE_AIRFLOW: enabled,
                        CONF_ADAPTIVE_SLOT: slot,
                        CONF_ADAPTIVE_KEEP_MANUAL: keep_manual,
                    }
                    if model_override:
                        new_options[CONF_MODEL_OVERRIDE] = model_override
                    else:
                        new_options.pop(CONF_MODEL_OVERRIDE, None)
                    if enabled and original is not None:
                        new_options[CONF_ADAPTIVE_ORIGINAL] = original
                    else:
                        new_options.pop(CONF_ADAPTIVE_ORIGINAL, None)
                    if enabled and original_unit is not None:
                        new_options[CONF_ADAPTIVE_ORIGINAL_UNIT] = original_unit
                    else:
                        new_options.pop(CONF_ADAPTIVE_ORIGINAL_UNIT, None)
                    if not enabled or not current_enabled or slot != current_slot:
                        new_options.pop(CONF_ADAPTIVE_LAST, None)
                    return self.async_create_entry(title="", data=new_options)

        return self.async_show_form(
            step_id="init",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_MODEL_OVERRIDE, default=options.get(CONF_MODEL_OVERRIDE, "")): str,
                    vol.Optional(CONF_ADAPTIVE_AIRFLOW, default=options.get(CONF_ADAPTIVE_AIRFLOW, False)): bool,
                    vol.Optional(CONF_ADAPTIVE_SLOT, default=options.get(CONF_ADAPTIVE_SLOT, DEFAULT_ADAPTIVE_SLOT)): SelectSelector(
                        SelectSelectorConfig(
                            options=[SelectOptionDict(value=slot, label=slot) for slot in ADAPTIVE_SLOTS],
                            mode=SelectSelectorMode.DROPDOWN,
                            translation_key="adaptive_slot",
                        )
                    ),
                    vol.Optional(CONF_ADAPTIVE_KEEP_MANUAL, default=options.get(CONF_ADAPTIVE_KEEP_MANUAL, True)): bool,
                }
            ),
        )
