# Contract Bindings — `DATABUS.agent.MQTT`

Part of the **APK.audio** contracts framework (`contracts/` at the APK.audio repository root:
`@apkaudio/contracts` for TypeScript, `apkaudio-contracts` for Rust, `apkaudio_contracts` for Python).
The Rust stub links `apkaudio-contracts`; the Python agents do not import `apkaudio_contracts` and spell
their topics themselves.

---

## No `System/Protocols/DATABUS.agent.MQTT/…` mailbox

Neither agent uses the `incoming/` / `outgoing/` mailbox shape. What they actually publish and subscribe to,
with `{base}` = `[topics] base` in `config.ini` (`APK.audio/System`):

### `mqtt_agent.py` (agent `mqtt-exchange`)

| Direction | Topic | Retain | Payload |
|---|---|---|---|
| publishes | `{base}/Heartbeat` | yes | `{"agent","device_id","status":"ONLINE","broker","timestamp","active_managers"}` on connect; the same document with `"status":"OFFLINE"` is the retained Last Will (fires on crash/kill) and is published on a clean exit |
| publishes | `APK.audio/System/BareMetal/{ESP32_Beskar2d2,HAL_Fader,MonitorProbes/LinuxDesktop,HID/SpaceNavigator}/config` | yes | `{"manager","info","source","broker","timestamp"}` |
| never writes | `APK.audio/System/Protocols/{token}/config` | — | owned by the process running the token (`owns_config_topic`) |
| never subscribes | `{base}/+/+/control` | — | a probe's `control` belongs to the process running the probe |
| publishes, `--demo` only | `…/ESP32_Beskar2d2/telemetry`, `…/HAL_Fader/telemetry` | no | synthetic numbers |

### `mqtt_db_manager.py --listen` (agent `mqtt-store`)

| Direction | Topic | What |
|---|---|---|
| subscribes | `#` | every message → `mqtt_logs`; `…/config` → `manager_configs`; numeric fields of `…/telemetry` → `telemetry_history` |

### `clear-retained-status.py --clear`

Publishes a zero-length retained payload to `<manager topic>/status` for each entry of `MANAGERS`, and nothing
else.

## Validation

The contracts validator runs from the repository root: `npm --prefix contracts run validate`.
