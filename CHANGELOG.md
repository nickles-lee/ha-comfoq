# Changelog

## 0.1.3

- Catch malformed timer replies in the adaptive and quick-timer paths too.

## 0.1.2

- Validate every airflow preset against its own live limits and neighbours.
- Serialise Home Assistant writes and recheck Away before activating adaptive airflow.
- Refuse to restore an adaptive baseline that no longer fits the current limits or airflow unit, or was changed outside Home Assistant.
- Track the airflow unit, retry failed sensor subscriptions and clean up setup failures.
- Refresh the active preset end, validate DST gaps and harden numeric/status handling.
- Add no-write setup, restore-conflict, unit-change, external-change, partial-failure and DST tests.

## 0.1.1

- Fix the manifest, license and brand images for HACS and hassfest.

## 0.1.0

Initial release of the fork, based on
[home-assistant-comfoconnect](https://github.com/michaelarnauts/home-assistant-comfoconnect) v0.7.0.

- Renamed the integration to **Zehnder ComfoQ** and the domain to `comfoq`.
- Added a UI setup flow with discovery, manual IP, PIN and re-authentication.
- Added devices for the bridge, the ventilation unit and every node on the bus.
- Added installer airflow preset numbers (Away / Low / Medium / High) with live ordering limits.
- Added the installer unbalance number (−15 % … +15 %).
- Added `datetime.comfoairq_away_until`, a quick away timer, a cancel button, an away-active binary sensor and the `comfoq.set_away` action.
- Added the full Unit Status sensor set, including active preset/end, flow restrictions, frost protection and fan modes.
- Added the optional adaptive airflow mode for direct target-airflow control, off by default.
- Added a model override for units that report another variant.
- Kept the common legacy entity names for an easier migration.
- Added tests, HACS/hassfest workflows, diagnostics and translations.
