"""Test the away-until datetime and the set_away action."""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import ANY
from zoneinfo import ZoneInfo

import pytest
from aiocomfoconnect.comfoconnect import TimerEntry
from custom_components.comfoq.const import DOMAIN
from homeassistant.components.datetime import ATTR_DATETIME, SERVICE_SET_VALUE
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

ENTITY_ID = "datetime.comfoairq_away_until"


async def test_initial_end_is_read_from_the_away_timer(hass: HomeAssistant, mock_comfoq: dict, init_integration: MockConfigEntry) -> None:
    """Test that an active away timer is shown as the time it ends."""
    mock_comfoq["get_timer"].side_effect = None
    mock_comfoq["get_timer"].return_value = TimerEntry(True, 0, 3600, 1800, 0)

    entity = hass.data["entity_components"]["datetime"].get_entity(ENTITY_ID)
    await entity.async_update()
    entity.async_write_ha_state()
    await hass.async_block_till_done()

    state = hass.states.get(ENTITY_ID)
    assert state.state not in ("unknown", "unavailable")
    end = datetime.fromisoformat(state.state)
    assert timedelta(minutes=29) < end - dt_util.utcnow() < timedelta(minutes=31)


async def test_set_value_starts_away_until(hass: HomeAssistant, mock_comfoq: dict, init_integration: MockConfigEntry) -> None:
    """Test that setting the datetime starts away mode with the remaining seconds."""
    until = dt_util.utcnow() + timedelta(hours=2)
    # After the write, the unit reports an active timer again.
    mock_comfoq["get_timer"].side_effect = None
    mock_comfoq["get_timer"].return_value = TimerEntry(True, 0, 7200, 7200, 0)

    await hass.services.async_call(
        "datetime",
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: ENTITY_ID, ATTR_DATETIME: until.isoformat()},
        blocking=True,
    )

    mock_comfoq["set_away"].assert_awaited_once()
    mode, remaining = mock_comfoq["set_away"].await_args.args[1:]
    assert mode is True
    assert 7100 < remaining < 7300
    assert hass.states.get(ENTITY_ID).state not in ("unknown", "unavailable")


async def test_set_value_in_the_past_is_refused(hass: HomeAssistant, mock_comfoq: dict, init_integration: MockConfigEntry) -> None:
    """Test that an end time in the past is refused."""
    entity = hass.data["entity_components"]["datetime"].get_entity(ENTITY_ID)

    with pytest.raises(HomeAssistantError) as failure:
        await entity.async_set_value(dt_util.utcnow() - timedelta(minutes=1))

    assert failure.value.translation_key == "away_until_in_past"
    mock_comfoq["set_away"].assert_not_awaited()


async def test_set_value_none_cancels_away(hass: HomeAssistant, mock_comfoq: dict, init_integration: MockConfigEntry) -> None:
    """Test that clearing the datetime cancels away mode."""
    entity = hass.data["entity_components"]["datetime"].get_entity(ENTITY_ID)

    await entity.async_set_value(None)

    mock_comfoq["set_away"].assert_awaited_once_with(ANY, False)
    assert hass.states.get(ENTITY_ID).state == "unknown"


async def test_set_away_action_with_duration(hass: HomeAssistant, mock_comfoq: dict, init_integration: MockConfigEntry) -> None:
    """Test the set_away action with a duration."""
    await hass.services.async_call(
        DOMAIN,
        "set_away",
        {ATTR_ENTITY_ID: ENTITY_ID, "duration": "01:00:00"},
        blocking=True,
    )

    mock_comfoq["set_away"].assert_awaited_once_with(ANY, True, 3600)


async def test_set_away_action_cancel(hass: HomeAssistant, mock_comfoq: dict, init_integration: MockConfigEntry) -> None:
    """Test that enabled: false cancels away mode."""
    await hass.services.async_call(
        DOMAIN,
        "set_away",
        {ATTR_ENTITY_ID: ENTITY_ID, "enabled": False},
        blocking=True,
    )

    mock_comfoq["set_away"].assert_awaited_once_with(ANY, False)


async def test_set_value_too_far_is_refused(hass: HomeAssistant, mock_comfoq: dict, init_integration: MockConfigEntry) -> None:
    """Test that an end time beyond the unit's signed timer range is refused."""
    entity = hass.data["entity_components"]["datetime"].get_entity(ENTITY_ID)

    with pytest.raises(HomeAssistantError) as failure:
        await entity.async_set_value(dt_util.utcnow() + timedelta(days=365 * 100))

    assert failure.value.translation_key == "away_until_too_far"
    mock_comfoq["set_away"].assert_not_awaited()


async def test_set_value_in_a_dst_gap_is_refused(hass: HomeAssistant, mock_comfoq: dict, init_integration: MockConfigEntry) -> None:
    """Test that a nonexistent local time at the spring-forward change is refused."""
    entity = hass.data["entity_components"]["datetime"].get_entity(ENTITY_ID)
    value = datetime(2026, 3, 29, 2, 30, tzinfo=ZoneInfo("Europe/Amsterdam"))

    with pytest.raises(HomeAssistantError) as failure:
        await entity.async_set_value(value)

    assert failure.value.translation_key == "away_until_invalid"
    mock_comfoq["set_away"].assert_not_awaited()
