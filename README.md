# Zehnder ComfoQ for Home Assistant

A modern, local integration for Zehnder **ComfoAir Q350 / Q450 / Q600** ventilation units with a **ComfoConnect LAN C** bridge.

This is a fork of [michaelarnauts/home-assistant-comfoconnect](https://github.com/michaelarnauts/home-assistant-comfoconnect), extended with:

- installer airflow preset and unbalance controls;
- an **Away until** datetime, quick timer, cancel button and action;
- the full **Unit Status** sensor set;
- an **opt-in adaptive airflow** mode that lets Home Assistant set a target airflow;
- a model override for units that report another variant than the one installed.

The integration is local-only. It talks to the bridge over the same undocumented LAN C protocol as the official ComfoControl app.

## Features

- **UI setup** with network discovery, manual IP entry, PIN and re-authentication.
- **Devices** for the bridge, the ventilation unit and every node on the bus (CO2 sensors, ComfoClime, ComfoCool, …).
- **Fan** with Away / Low / Medium / High and Auto / Manual.
- **Balance mode**: Balance / Extract only / Supply only.
- **Bypass**: Auto / Activated / Deactivated.
- **Temperature profile**: Warm / Normal / Cool, Adaptive / Fixed mode, and the three profile temperatures.
- **Sensor ventilation**: Temperature passive, Humidity comfort and Humidity protection, each Off / Auto only / On.
- **Away**: a datetime "until", a quick duration timer, a cancel button, an active binary sensor and a `comfoq.set_away` action.
- **Unit status**: active preset and its end, flow restrictions, frost protection, fan modes, device state, filter state, schedule step, temperatures, humidity, fan speed/duty/flow, power/energy and alarms.
- **Installer settings**: the four airflow presets and the unbalance, as config entities disabled by default.
- **Adaptive airflow**: optional, off by default, for direct target-airflow control from Home Assistant.
- **Diagnostics**, translated entity names and a device for every node.

## Installation

### HACS / Marketplace

1. Open **HACS** (or **Settings → Marketplace** on Home Assistant 2026.11+).
2. Add `https://github.com/nickles-lee/ha-comfoq` as a **custom repository** of type **Integration**.
3. Install **Zehnder ComfoQ**.
4. Restart Home Assistant.

### Manual

Copy `custom_components/comfoq` into your `config/custom_components` directory and restart Home Assistant.

## Setup

1. Go to **Settings → Devices & Services → Add Integration**.
2. Search for **Zehnder ComfoQ**.
3. Pick the discovered bridge, or enter its IP address.
4. Enter the bridge PIN. The default is `0000`.
5. If the bridge is busy, close the official ComfoControl app and retry.

The integration discovers the ventilation unit and every node on the ComfoNet bus and creates a device for each.

## Controls

| Entity | Description |
|---|---|
| `fan.comfoairq` | Away / Low / Medium / High, with Auto / Manual preset modes. |
| `select.comfoairq_ventilation_mode` | Auto / Manual. |
| `select.comfoairq_balance_mode` | Balance / Extract only / Supply only. |
| `select.comfoairq_bypass_mode` | Auto / Activated / Deactivated. |
| `select.comfoairq_temperature_profile` | Warm / Normal / Cool. |
| `select.comfoairq_temperature_profile_mode` | Adaptive / Fixed. |
| `select.comfoairq_temperature_sensor_ventilation` | Temperature passive: Off / Auto only / On. |
| `select.comfoairq_humidity_comfort_ventilation` | Humidity comfort: Off / Auto only / On. |
| `select.comfoairq_humidity_protection_ventilation` | Humidity protection: Off / Auto only / On. |
| `number.comfoairq_warm_profile_temperature` | Fixed-mode Warm setpoint. |
| `number.comfoairq_normal_profile_temperature` | Fixed-mode Normal setpoint. |
| `number.comfoairq_cool_profile_temperature` | Fixed-mode Cool setpoint. |
| `number.comfoairq_heating_rmot_threshold` | Heating season RMOT limit (disabled by default). |
| `number.comfoairq_cooling_rmot_threshold` | Cooling season RMOT limit (disabled by default). |

The RMOT thresholds and the profile temperatures are config entities. The profile temperatures are enabled by default; the RMOT thresholds are not.

## Away mode

- `datetime.comfoairq_away_until` shows when Away ends while a timer is running. Set it to start Away until that moment.
- `select.comfoairq_away_quick_timer` gives quick durations: 10/20/30/60 minutes, 2/8/24 hours, 7/14 days. `Active` is a status; selecting it does not start a timer.
- `button.comfoairq_cancel_away` stops Away.
- `binary_sensor.comfoairq_away_active` reports whether Away is active.
- The `comfoq.set_away` action takes `until` or `duration`, and `enabled: false` to cancel.
- A nonexistent local time at the spring-forward change is rejected. An ambiguous time at the autumn change uses the offset Home Assistant supplies.

```yaml
action: comfoq.set_away
target:
  entity_id: datetime.comfoairq_away_until
data:
  until: "2026-12-24 18:00:00"
```

```yaml
action: comfoq.set_away
target:
  entity_id: datetime.comfoairq_away_until
data:
  duration: "02:00:00"
```

## Installer airflow settings

The four airflow presets and the unbalance are **disabled by default**. Enable them in the entity registry when you need them:

- `number.comfoairq_installer_away_airflow`
- `number.comfoairq_installer_low_airflow`
- `number.comfoairq_installer_medium_airflow`
- `number.comfoairq_installer_high_airflow`
- `number.comfoairq_installer_unbalance`

They are config entities and use the unit's live limits. The presets must stay in order:

**Away ≤ Low ≤ Medium ≤ High**

The integration limits each number to its neighbours, with the unit's step (usually 5 m³/h), so the order cannot be broken from Home Assistant. Set the highest preset first and work down, as the Zehnder installer manual advises.

The unbalance range is −15 % … +15 % in 0.1 % steps. A positive value reduces the supply air (extract bias); a negative value reduces the extract air (supply bias).

> **This is a commissioning setting.** Change it only if you know the airflow design of the house. The LAN API does not enforce the unit's installer password, so the integration deliberately has no password prompt. The unit's installer code (4210 in NL/DE, 2468 in BE) is only needed on the unit or in the official app.

## Adaptive airflow (optional, off by default)

Adaptive airflow gives Home Assistant a single target-airflow number for direct control. It is **off by default** and does not need to be enabled.

How it works:

1. Enable **Adaptive airflow** in **Settings → Devices & Services → Zehnder ComfoQ → Configure**.
2. Choose the modulation slot: **Low** or **Medium** (default Medium).
3. A `number.comfoairq_adaptive_airflow` entity appears.
4. Setting it writes the chosen preset and activates it, and switches the unit to **Manual** so the value is not treated as a temporary Auto override (configurable).

**High is never used** as the modulation slot. The unit's own Passive temperature, Humidity protection and Boost all use PRESET 3 / High, so keeping High fixed preserves those functions. Low and Medium are safe.

The target range is the slot's current neighbours, and the step is the unit's airflow step (usually 5 m³/h):

- Slot **Low**: Away … Medium.
- Slot **Medium**: Low … High.

To use the full commissioned range, widen the anchors first:

- **Modulate Low**: set Medium = High = the maximum, then Low can span Away … High.
- **Modulate Medium**: set Low = Away = the minimum, then Medium can span Away … High.

Use the four installer flow numbers for this.

When the option is turned off, the integration writes the original slot value back only if that value still fits the current preset limits and the unit still uses the same airflow unit. If it does not, the options flow refuses to restore and asks you to correct it manually; it never overwrites a newer commissioning change. It does **not** restore when Home Assistant stops or restarts: the unit keeps the last commanded value. The options flow warns about the persistent writes to the unit's configuration memory. Do not change the adaptive value more often than necessary.

## Unit status sensors

The app's **STATUS** menu is covered by:

| Status menu | Entities |
|---|---|
| Errors | `binary_sensor.comfoairq_active_alarms`, `comfoq_alarm` event |
| Flow restrictions | `sensor.comfoairq_flow_restriction` (all reasons as attributes) and `binary_sensor.comfoairq_flow_restriction_active` |
| Unit | The unit device: model, serial, firmware, hardware and article number |
| Scheduler | `sensor.comfoairq_active_preset`, `sensor.comfoairq_active_preset_end`, `sensor.comfoairq_schedule_step` |
| Temp. and humidity | Inside/outside/supply/exhaust temperature and humidity |
| Bypass state | `sensor.comfoairq_bypass_state` |
| Frost protection | `sensor.comfoairq_frost_protection` and `binary_sensor.comfoairq_frost_protection_unbalance_active` |
| Frost preheater | `sensor.comfoairq_preheater_power_usage` and `sensor.comfoairq_frost_preheater_power` |
| Analog input | `sensor.comfoairq_analog_input_1…4` |
| Subsoil heat exchanger | `sensor.comfoairq_comfofond_*` |
| ComfoCool | `sensor.comfoairq_comfocool_*` and the ComfoCool binary sensor |
| Season detection | Heating/cooling season binary sensors, current RMOT, RMOT limits |
| Fans | Supply/exhaust fan speed, duty and airflow, and the fan modes |
| Energy | Power, energy, preheater energy, avoided heating/cooling |

Some sensors are diagnostic and disabled by default; enable them in the entity registry.

## Migration from the legacy integration

The built-in `comfoconnect` integration is YAML-only and has no devices. To move:

1. Remove the `comfoconnect:` block and the `sensor:` / `fan:` platform entries from `configuration.yaml`.
2. Restart Home Assistant.
3. Delete the old orphaned entities and devices.
4. Add **Zehnder ComfoQ** and select the bridge.
5. Check your automations. The common entity IDs are kept (`fan.comfoairq`, `sensor.comfoairq_inside_temperature`, `sensor.comfoairq_power_usage`, `sensor.comfoairq_energy_total`, …).

Do not run the legacy `comfoconnect` integration and this integration at the same time. If you used the upstream HACS integration, remove it first; both would create the same entities.

## Model override

Some units report a different model than the installed unit, for example a Q450 that reports a Q600 main board. Set **Model override** in the options to the label you want on the device, e.g. `ComfoAir Q450`. Leave it empty to use what the unit reports.

## Troubleshooting

- **The bridge is busy**: close the ComfoControl app. The LAN C bridge has a limited number of sessions.
- **Invalid PIN**: the bridge PIN is `0000` by default; it can be changed in the official app.
- **Entity unavailable**: Home Assistant is reconnecting to the bridge. Check the bridge's IP and the network.
- **Adaptive airflow unavailable**: Away mode is active. Cancel Away first.
- **Unknown values**: the unit does not report that value, or the property is not supported by its firmware.
- **Installer airflow numbers unavailable**: the unit's airflow unit is unknown or unsupported. Check the unit's flow unit setting; the integration disables airflow writes rather than guess.
- **Model shows Q600 instead of Q450**: set the model override in the options.

## Known limitations

- CO2 sensor PDO indices are assigned when the integration starts. After adding or removing a CO2 sensor, reload the integration so the remaining sensors keep their readings.
- Home Assistant serialises its own writes, but the official app can still change Away or a preset at the same time. The integration rechecks Away before activating an adaptive airflow and refuses to overwrite a preset it no longer recognises.
- The unit's own schedule can override a temporary speed change in Auto mode. Adaptive airflow switches to Manual by default so its value sticks.

## Credits

This integration is a fork of [michaelarnauts/home-assistant-comfoconnect](https://github.com/michaelarnauts/home-assistant-comfoconnect) by Michaël Arnauts, which is built on [aiocomfoconnect](https://github.com/michaelarnauts/aiocomfoconnect). The protocol documentation and the original integration made this work possible.

Licensed under the MIT License. See [LICENSE](LICENSE).

This is an unofficial integration and is not affiliated with or endorsed by Zehnder Group.
