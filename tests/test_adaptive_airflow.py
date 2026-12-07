"""Test the options flow and the installer/adaptive airflow numbers."""

from __future__ import annotations

from unittest.mock import ANY, MagicMock

import pytest
from aiocomfoconnect.exceptions import AioComfoConnectTimeout
from aiocomfoconnect.properties import (
    PROPERTY_FLOW_AWAY,
    PROPERTY_FLOW_HIGH,
    PROPERTY_FLOW_LOW,
    PROPERTY_FLOW_MEDIUM,
    PropertyConstraints,
)
from custom_components.comfoq.const import (
    CONF_ADAPTIVE_AIRFLOW,
    CONF_ADAPTIVE_KEEP_MANUAL,
    CONF_ADAPTIVE_LAST,
    CONF_ADAPTIVE_ORIGINAL,
    CONF_ADAPTIVE_ORIGINAL_UNIT,
    CONF_ADAPTIVE_SLOT,
    CONF_MODEL_OVERRIDE,
    DOMAIN,
)
from custom_components.comfoq.properties import PROPERTY_AIRFLOW_UNIT, PROPERTY_UNBALANCE
from homeassistant.components.number import ATTR_VALUE, SERVICE_SET_VALUE
from homeassistant.components.number import DOMAIN as NUMBER_DOMAIN
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from tests.conftest import BRIDGE_UUID

pytestmark = pytest.mark.usefixtures("entity_registry_enabled_by_default")


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load the integration from custom_components."""
    return


async def test_flow_numbers_are_limited_by_their_neighbours(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Test that each preset can only be set between its neighbours, and that the numbers show the unit's unit."""
    away = hass.states.get("number.comfoairq_installer_away_airflow")
    low = hass.states.get("number.comfoairq_installer_low_airflow")
    medium = hass.states.get("number.comfoairq_installer_medium_airflow")
    high = hass.states.get("number.comfoairq_installer_high_airflow")

    assert (away.attributes["min"], away.attributes["max"]) == (90, 125)
    assert (low.attributes["min"], low.attributes["max"]) == (90, 200)
    assert (medium.attributes["min"], medium.attributes["max"]) == (125, 300)
    assert (high.attributes["min"], high.attributes["max"]) == (200, 480)
    assert away.attributes["unit_of_measurement"] == "m³/h"


async def test_flow_set_value(hass: HomeAssistant, mock_comfoq: dict[str, MagicMock], init_integration: MockConfigEntry) -> None:
    """Test that a flow value is written to its own property."""
    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: "number.comfoairq_installer_medium_airflow", ATTR_VALUE: 250},
        blocking=True,
    )
    mock_comfoq["set_property"].assert_awaited_once_with(ANY, PROPERTY_FLOW_MEDIUM, 250)


async def test_unbalance_set_value(hass: HomeAssistant, mock_comfoq: dict[str, MagicMock], init_integration: MockConfigEntry) -> None:
    """Test that the unbalance is written in percent, negative for a supply bias."""
    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: "number.comfoairq_installer_unbalance", ATTR_VALUE: -2.5},
        blocking=True,
    )
    mock_comfoq["set_property"].assert_awaited_once_with(ANY, PROPERTY_UNBALANCE, -2.5)


async def test_adaptive_is_off_by_default(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Test that adaptive airflow is not created unless the option is enabled."""
    assert hass.states.get("number.comfoairq_adaptive_airflow") is None


async def test_options_enable_adaptive(hass: HomeAssistant, mock_comfoq: dict[str, MagicMock], init_integration: MockConfigEntry) -> None:
    """Test that enabling adaptive airflow stores the commissioned value and creates the number."""
    result = await hass.config_entries.options.async_init(init_integration.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_MODEL_OVERRIDE: "",
            CONF_ADAPTIVE_AIRFLOW: True,
            CONF_ADAPTIVE_SLOT: "medium",
            CONF_ADAPTIVE_KEEP_MANUAL: True,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert init_integration.options[CONF_ADAPTIVE_AIRFLOW] is True
    assert init_integration.options[CONF_ADAPTIVE_SLOT] == "medium"
    assert init_integration.options[CONF_ADAPTIVE_ORIGINAL] == 200
    assert hass.states.get("number.comfoairq_adaptive_airflow") is not None


async def test_options_disable_adaptive_restores_the_value(
    hass: HomeAssistant, mock_comfoq: dict[str, MagicMock], mock_config_entry: MockConfigEntry
) -> None:
    """Test that disabling adaptive airflow writes the commissioned value back and removes the number."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        options={
            CONF_ADAPTIVE_AIRFLOW: True,
            CONF_ADAPTIVE_SLOT: "medium",
            CONF_ADAPTIVE_ORIGINAL: 200,
            CONF_ADAPTIVE_KEEP_MANUAL: True,
        },
    )
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("number.comfoairq_adaptive_airflow") is not None

    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_MODEL_OVERRIDE: "",
            CONF_ADAPTIVE_AIRFLOW: False,
            CONF_ADAPTIVE_SLOT: "medium",
            CONF_ADAPTIVE_KEEP_MANUAL: True,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    mock_comfoq["set_property"].assert_awaited_once_with(ANY, PROPERTY_FLOW_MEDIUM, 200)
    assert CONF_ADAPTIVE_ORIGINAL not in mock_config_entry.options
    assert hass.states.get("number.comfoairq_adaptive_airflow").state == STATE_UNAVAILABLE


async def test_options_switch_slot_restores_the_old_slot(
    hass: HomeAssistant, mock_comfoq: dict[str, MagicMock], mock_config_entry: MockConfigEntry
) -> None:
    """Test that switching the adaptive slot restores Low and stores Medium."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        options={
            CONF_ADAPTIVE_AIRFLOW: True,
            CONF_ADAPTIVE_SLOT: "low",
            CONF_ADAPTIVE_ORIGINAL: 125,
            CONF_ADAPTIVE_KEEP_MANUAL: True,
        },
    )
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_MODEL_OVERRIDE: "",
            CONF_ADAPTIVE_AIRFLOW: True,
            CONF_ADAPTIVE_SLOT: "medium",
            CONF_ADAPTIVE_KEEP_MANUAL: True,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    mock_comfoq["set_property"].assert_awaited_once_with(ANY, PROPERTY_FLOW_LOW, 125)
    assert mock_config_entry.options[CONF_ADAPTIVE_SLOT] == "medium"
    assert mock_config_entry.options[CONF_ADAPTIVE_ORIGINAL] == 200


async def test_options_model_override(hass: HomeAssistant, device_registry: dr.DeviceRegistry, init_integration: MockConfigEntry) -> None:
    """Test that the model override is shown on the unit's device."""
    result = await hass.config_entries.options.async_init(init_integration.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_MODEL_OVERRIDE: "ComfoAir Q450",
            CONF_ADAPTIVE_AIRFLOW: False,
            CONF_ADAPTIVE_SLOT: "medium",
            CONF_ADAPTIVE_KEEP_MANUAL: True,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    device = device_registry.async_get_device_by_identifier((DOMAIN, BRIDGE_UUID), init_integration.entry_id)
    assert device.model == "ComfoAir Q450"


async def test_adaptive_set_value(hass: HomeAssistant, mock_comfoq: dict[str, MagicMock], mock_config_entry: MockConfigEntry) -> None:
    """Test that setting the adaptive airflow writes the slot, switches to manual, and activates it."""
    from aiocomfoconnect.const import VentilationMode, VentilationSpeed

    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        options={
            CONF_ADAPTIVE_AIRFLOW: True,
            CONF_ADAPTIVE_SLOT: "medium",
            CONF_ADAPTIVE_ORIGINAL: 200,
            CONF_ADAPTIVE_KEEP_MANUAL: True,
        },
    )
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: "number.comfoairq_adaptive_airflow", ATTR_VALUE: 150},
        blocking=True,
    )

    mock_comfoq["set_property"].assert_awaited_once_with(ANY, PROPERTY_FLOW_MEDIUM, 150)
    mock_comfoq["set_mode"].assert_awaited_once_with(ANY, VentilationMode.MANUAL)
    mock_comfoq["set_speed"].assert_awaited_once_with(ANY, VentilationSpeed.MEDIUM)


async def test_adaptive_requires_away_to_be_off(hass: HomeAssistant, mock_comfoq: dict[str, MagicMock], mock_config_entry: MockConfigEntry) -> None:
    """Test that adaptive airflow refuses to run while away mode is active."""

    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        options={
            CONF_ADAPTIVE_AIRFLOW: True,
            CONF_ADAPTIVE_SLOT: "medium",
            CONF_ADAPTIVE_ORIGINAL: 200,
            CONF_ADAPTIVE_KEEP_MANUAL: True,
        },
    )
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    mock_comfoq["get_away"].return_value = True
    entity = hass.data["entity_components"]["number"].get_entity("number.comfoairq_adaptive_airflow")
    with pytest.raises(HomeAssistantError) as failure:
        await entity.async_set_native_value(150)

    assert failure.value.translation_key == "adaptive_away_active"
    mock_comfoq["set_property"].assert_not_awaited()
    mock_comfoq["set_speed"].assert_not_awaited()


async def test_away_active_sensor_follows_the_preset_timers(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Test that the away-active binary sensor follows bit 11 of the running timers."""
    from aiocomfoconnect.sensors import SENSOR_PRESET_TIMERS
    from tests.conftest import push_sensor

    push_sensor(init_integration, SENSOR_PRESET_TIMERS, 2048)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.comfoairq_away_active").state == "on"

    push_sensor(init_integration, SENSOR_PRESET_TIMERS, 0)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.comfoairq_away_active").state == "off"


async def test_flow_restriction_shows_every_reason(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Test that the flow restriction sensor has the first reason as state and all reasons as attributes."""
    from aiocomfoconnect.sensors import SENSOR_AIRFLOW_CONSTRAINTS
    from tests.conftest import push_sensor

    push_sensor(init_integration, SENSOR_AIRFLOW_CONSTRAINTS, ["Resistance", "FrostProtection"])
    await hass.async_block_till_done()

    state = hass.states.get("sensor.comfoairq_flow_restriction")
    assert state.state == "Resistance, FrostProtection"
    assert state.attributes["reasons"] == ["Resistance", "FrostProtection"]
    assert hass.states.get("binary_sensor.comfoairq_flow_restriction_active").state == "on"


async def test_active_preset_end(hass: HomeAssistant, mock_comfoq: dict[str, MagicMock], init_integration: MockConfigEntry) -> None:
    """Test that the active preset end reads the timer of the preset the unit pushes."""
    from datetime import datetime, timedelta

    from aiocomfoconnect.comfoconnect import TimerEntry
    from aiocomfoconnect.sensors import SENSOR_OPERATING_MODE_2
    from tests.conftest import push_sensor

    mock_comfoq["get_timer"].side_effect = None
    mock_comfoq["get_timer"].return_value = TimerEntry(True, 0, 1800, 900, 0)
    push_sensor(init_integration, SENSOR_OPERATING_MODE_2, 11)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.comfoairq_active_preset_end")
    assert state.state not in ("unknown", "unavailable")
    end = datetime.fromisoformat(state.state)
    assert abs((end - (dt_util.utcnow() + timedelta(seconds=900))).total_seconds()) < 10

    push_sensor(init_integration, SENSOR_OPERATING_MODE_2, 255)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.comfoairq_active_preset_end").state == "unknown"


async def test_setup_writes_nothing(hass: HomeAssistant, mock_comfoq: dict[str, MagicMock], init_integration: MockConfigEntry) -> None:
    """Test that setting up the integration only reads from the unit."""
    for method in (
        "set_property",
        "set_mode",
        "set_speed",
        "set_away",
        "set_boost",
        "set_bypass",
        "set_balance_mode",
        "set_temperature_profile",
        "set_comfocool_mode",
        "clear_errors",
    ):
        mock_comfoq[method].assert_not_awaited()


async def test_setup_with_adaptive_writes_nothing(hass: HomeAssistant, mock_comfoq: dict[str, MagicMock], mock_config_entry: MockConfigEntry) -> None:
    """Test that enabling adaptive airflow does not write during setup."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        options={
            CONF_ADAPTIVE_AIRFLOW: True,
            CONF_ADAPTIVE_SLOT: "medium",
            CONF_ADAPTIVE_ORIGINAL: 200,
            CONF_ADAPTIVE_ORIGINAL_UNIT: 3,
            CONF_ADAPTIVE_KEEP_MANUAL: True,
        },
    )
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    for method in ("set_property", "set_mode", "set_speed"):
        mock_comfoq[method].assert_not_awaited()


async def test_options_restore_conflict_is_refused(
    hass: HomeAssistant, mock_comfoq: dict[str, MagicMock], mock_config_entry: MockConfigEntry
) -> None:
    """Test that a baseline that no longer fits the current limits is not written."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        options={
            CONF_ADAPTIVE_AIRFLOW: True,
            CONF_ADAPTIVE_SLOT: "medium",
            CONF_ADAPTIVE_ORIGINAL: 200,
            CONF_ADAPTIVE_ORIGINAL_UNIT: 3,
            CONF_ADAPTIVE_KEEP_MANUAL: True,
        },
    )
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    def constraints(bridge, prop, node_id=None):
        if prop == PROPERTY_FLOW_AWAY:
            return PropertyConstraints(90, 90, 250, 5)
        if prop == PROPERTY_FLOW_LOW:
            return PropertyConstraints(250, 90, 300, 5)
        if prop == PROPERTY_FLOW_MEDIUM:
            return PropertyConstraints(300, 90, 480, 5)
        if prop == PROPERTY_FLOW_HIGH:
            return PropertyConstraints(320, 200, 500, 5)
        raise AssertionError("unexpected property")

    mock_comfoq["get_property_constraints"].side_effect = constraints

    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_MODEL_OVERRIDE: "",
            CONF_ADAPTIVE_AIRFLOW: False,
            CONF_ADAPTIVE_SLOT: "medium",
            CONF_ADAPTIVE_KEEP_MANUAL: True,
        },
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "restore_conflict"}
    mock_comfoq["set_property"].assert_not_awaited()


async def test_options_unit_change_is_refused(hass: HomeAssistant, mock_comfoq: dict[str, MagicMock], mock_config_entry: MockConfigEntry) -> None:
    """Test that a baseline saved in another airflow unit is not restored."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        options={
            CONF_ADAPTIVE_AIRFLOW: True,
            CONF_ADAPTIVE_SLOT: "medium",
            CONF_ADAPTIVE_ORIGINAL: 200,
            CONF_ADAPTIVE_ORIGINAL_UNIT: 3,
            CONF_ADAPTIVE_KEEP_MANUAL: True,
        },
    )
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    async def get_property(bridge, prop, node_id=None):
        if prop == PROPERTY_AIRFLOW_UNIT:
            return 2
        raise AssertionError("unexpected property")

    mock_comfoq["get_property"].side_effect = get_property

    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_MODEL_OVERRIDE: "",
            CONF_ADAPTIVE_AIRFLOW: False,
            CONF_ADAPTIVE_SLOT: "medium",
            CONF_ADAPTIVE_KEEP_MANUAL: True,
        },
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "unit_changed"}
    mock_comfoq["set_property"].assert_not_awaited()


async def test_adaptive_partial_failure_is_reported(
    hass: HomeAssistant, mock_comfoq: dict[str, MagicMock], mock_config_entry: MockConfigEntry
) -> None:
    """Test that a failed activation after a successful write is reported as a partial change."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        options={
            CONF_ADAPTIVE_AIRFLOW: True,
            CONF_ADAPTIVE_SLOT: "medium",
            CONF_ADAPTIVE_ORIGINAL: 200,
            CONF_ADAPTIVE_ORIGINAL_UNIT: 3,
            CONF_ADAPTIVE_KEEP_MANUAL: True,
        },
    )
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    mock_comfoq["set_speed"].side_effect = AioComfoConnectTimeout("No answer")
    entity = hass.data["entity_components"]["number"].get_entity("number.comfoairq_adaptive_airflow")

    with pytest.raises(HomeAssistantError) as failure:
        await entity.async_set_native_value(150)

    assert failure.value.translation_key == "adaptive_partial_failed"
    mock_comfoq["set_property"].assert_awaited_once()


async def test_options_external_change_is_refused(hass: HomeAssistant, mock_comfoq: dict[str, MagicMock], mock_config_entry: MockConfigEntry) -> None:
    """Test that a slot changed outside Home Assistant is not overwritten on restore."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        options={
            CONF_ADAPTIVE_AIRFLOW: True,
            CONF_ADAPTIVE_SLOT: "medium",
            CONF_ADAPTIVE_ORIGINAL: 200,
            CONF_ADAPTIVE_ORIGINAL_UNIT: 3,
            CONF_ADAPTIVE_LAST: 150,
            CONF_ADAPTIVE_KEEP_MANUAL: True,
        },
    )
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    def constraints(bridge, prop, node_id=None):
        if prop == PROPERTY_FLOW_AWAY:
            return PropertyConstraints(90, 90, 125, 5)
        if prop == PROPERTY_FLOW_LOW:
            return PropertyConstraints(125, 90, 200, 5)
        if prop == PROPERTY_FLOW_MEDIUM:
            return PropertyConstraints(180, 90, 480, 5)
        if prop == PROPERTY_FLOW_HIGH:
            return PropertyConstraints(300, 200, 480, 5)
        raise AssertionError("unexpected property")

    mock_comfoq["get_property_constraints"].side_effect = constraints

    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_MODEL_OVERRIDE: "",
            CONF_ADAPTIVE_AIRFLOW: False,
            CONF_ADAPTIVE_SLOT: "medium",
            CONF_ADAPTIVE_KEEP_MANUAL: True,
        },
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "external_change"}
    mock_comfoq["set_property"].assert_not_awaited()
