# Contract Bindings — `DATABUS.agent.MQTT`

Part of the **APK.audio** contracts framework (`contracts/` at the APK.audio repository root:
`@apkaudio/contracts` for TypeScript, `apkaudio-contracts` for Rust, `apkaudio_contracts` for Python).
`exchange_bus.py` imports `apkaudio_contracts` (installed, or the nearest ancestor `contracts/python`) and
takes the topic root, the `incoming`/`api` leaves and the broker-credential rule (`broker_auth`) from it.

The full contract page is [🤝Standards and Protocols/CONTRACTS.md](%F0%9F%A4%9DStandards%20and%20Protocols/CONTRACTS.md).

---

## No `System/Protocols/DATABUS.agent.MQTT/…` mailbox

Neither agent uses the `incoming/` / `outgoing/` mailbox shape. What they actually publish and subscribe to,
with `{base}` = `apkaudio_contracts.ROOT` + `/System` (`APK.audio/System`):

### `mqtt_agent.py` (agent `mqtt-exchange`)

| Direction | Topic | Retain | Payload |
|---|---|---|---|
| publishes | `{base}/Agents/BareMetal_MQTT_Exchange` (family `agents`) | yes, qos 1 | an **AgentHeartbeat** (`contracts/src/heartbeat.ts`): `{"schemaVersion":1,"agent":"BareMetal_MQTT_Exchange","status":"online","startedAt","lastBeat","host","pid"}` plus the tolerated extras `device_id`, `broker`, `contract_version`, `active_managers`, `managers` — on connect, every 10 s (`BEAT_INTERVAL_MS`) and whenever the roster's token set changes; `managers` is `{token: {name?, version?, contract_version?}}` read from `incoming/api`, `active_managers` its size. The same document with `"status":"offline"` and an empty roster is the retained Last Will (`lastBeat` = connect time, contract H2) and is published on a clean exit. Pinned by `test/check-heartbeat.py`, which first proves its rules against `contracts/vectors/payloads/AgentHeartbeat`. The old `{base}/Heartbeat` (undeclared, uppercase ONLINE) is no longer written; `clear-retained-status.py` clears it |
| subscribes | `{base}/Protocols/+/incoming/api` | — | every plugin's retained self-description (the roster source); an empty payload retracts |
| never writes | any `<manager>/config` or `<manager>/status` | — | it runs no manager (2026-10-30 audit) |
| never writes | `APK.audio/System/Protocols/{token}/config` | — | owned by the process running the token (`owns_config_topic`) |
| never subscribes | `{base}/+/+/control` | — | a probe's `control` belongs to the process running the probe |
| publishes, `--demo` only | `…/ESP32_Beskar2d2/telemetry`, `…/HAL_Fader/telemetry` | no | synthetic numbers |

### `mqtt_db_manager.py --listen` (agent `mqtt-store`)

| Direction | Topic | What |
|---|---|---|
| subscribes | `#` | every message (rows older than `[database] log_retention_days` are pruned hourly) → `mqtt_logs`; `…/config` → `manager_configs`; numeric fields of `…/telemetry` → `telemetry_history` |

### `clear-retained-status.py --clear`

Publishes a zero-length retained payload to the `/status` and `/config` of the fourteen topics the old manager
table named (`LEGACY_MANAGER_TOPICS`) — a `/config` only when it carries the old agent's own
`{"source":"APK:BareMetal","manager":…}` shape — and nothing else.

## Validation

The contracts validator runs from the repository root: `npm --prefix contracts run validate`.
