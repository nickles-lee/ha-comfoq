"""The icons live in icons.json, keyed by the entities' translation keys."""

import json
from pathlib import Path
from types import SimpleNamespace

from custom_components.comfoq.binary_sensor import SENSOR_TYPES as BINARY_SENSOR_TYPES
from custom_components.comfoq.binary_sensor import ComfoConnectAlarmBinarySensor
from custom_components.comfoq.button import BUTTON_TYPES
from custom_components.comfoq.fan import ComfoConnectFan
from custom_components.comfoq.number import FLOW_NUMBER_TYPES, NUMBER_TYPES
from custom_components.comfoq.select import SELECT_TYPES
from custom_components.comfoq.sensor import SENSOR_TYPES

ICONS = json.loads((Path(__file__).parent.parent / "custom_components" / "comfoq" / "icons.json").read_text())


def test_icons_belong_to_entities_and_not_to_the_code() -> None:
    """Every icon has an entity with its translation key, and no entity sets an icon in code."""
    bridge = SimpleNamespace(uuid="test", is_available=True, active_alarms={})
    descriptions = {
        "sensor": SENSOR_TYPES,
        "binary_sensor": BINARY_SENSOR_TYPES,
        "select": SELECT_TYPES,
        "number": (*NUMBER_TYPES, *FLOW_NUMBER_TYPES),
        "button": BUTTON_TYPES,
    }
    keys = {platform: {description.translation_key for description in items} for platform, items in descriptions.items()}
    keys["binary_sensor"].update({ComfoConnectAlarmBinarySensor(bridge).translation_key, "away_active"})
    keys["sensor"].update({"flow_restriction", "active_preset_end"})
    keys["number"].add("adaptive_airflow")
    keys["datetime"] = {"away_until"}
    keys["fan"] = {ComfoConnectFan(bridge, None).translation_key}

    for platform, icons in ICONS["entity"].items():
        assert set(icons) <= keys[platform]
    assert all(description.icon is None for items in descriptions.values() for description in items)
    assert ComfoConnectFan(bridge, None).icon is None
    assert ICONS["services"]["start_boost"]["service"]
