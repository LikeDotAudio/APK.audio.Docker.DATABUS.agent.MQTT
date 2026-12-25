# Contracts: DATABUS.agent.MQTT

`exchange_bus.py` takes the topic root, the `incoming/api` names and the login rule from `apkaudio_contracts`.

## MQTT

| Direction | Topic | QoS, retain | Payload | Kept at |
|---|---|---|---|---|
| publish | `APK.audio/System/Agents/BareMetal_MQTT_Exchange` | 1, retained; every 10 s | AgentHeartbeat (below) | `mqtt_agent.py:187`, `:234` |
| will | the same topic | retained | the same with `status: offline` and empty roster | `mqtt_agent.py:303` |
| subscribe | `APK.audio/System/Protocols/+/incoming/api` | 1 | plugin self-description; empty payload removes it | `mqtt_agent.py:150`-`:185` |
| publish (`--demo` only) | `APK.audio/System/BareMetal/ESP32_Beskar2d2/telemetry` `{bldc_rpm, hall_sensor, proximity_mm, current_mA}`; `.../HAL_Fader/telemetry` `{ch1_db, ch2_db, master_vca}`; every 1.5 s | QoS 0, not retained | synthetic numbers | `mqtt_agent.py:245-287` |
| subscribe (store) | `#` | | every message | `mqtt_db_manager.py:276` |

The agent writes no `<manager>/config` and no `/status` (`mqtt_agent.py:60`). It subscribes to no `control` topic.

AgentHeartbeat: `schemaVersion`, `agent`, `status`, `startedAt`, `lastBeat`, `host`, `pid`, plus `device_id`, `broker`, `contract_version`, `active_managers`, `managers` (`{token: {name, version, contract_version}}`). The shape is in `contracts/src/heartbeat.ts`; `test/check-heartbeat.py` holds it.

## Loopback HTTP (`loopback_telemetry.py`)

`GET /status` and `GET /telemetry` on `127.0.0.1` only. Port from `--telemetry-port`, else `APK_TELEMETRY_PORT`; neither means no server. The node sets 8236 (exchange) and 8237 (store).

`GET /status` answers `{schemaVersion, agent, state, reason}`. `GET /telemetry` answers `{schemaVersion, agent, kind, status, title, version, state, reason, uptime_s, counters}`. Another method gives 405, another path 404 (`loopback_telemetry.py:109-130`). `version` is `APK_IMAGE_REV`, else `unknown` (`:204`). The agent names are `mqtt-exchange` and `mqtt-store`.

Counters: `packets_received`, `messages_published`, `publish_failures`, `unread_config_keys` (`:47`).

## Command line

| Script | Options |
|---|---|
| `mqtt_agent.py` | `--broker`, `--port`, `--device-id`, `--telemetry-port`, `--dry-run`, `--demo` |
| `mqtt_db_manager.py` | `--init`, `--listen`, `--query`, `--broker`, `--port`, `--telemetry-port` |
| `clear-retained-status.py` | `--host`, `--port`, `--list`, `--clear` |

`--port` of `mqtt_agent.py` applies only with `--broker`. `--query` prints the last 20 rows. No mode prints the database path (`mqtt_db_manager.py:313-340`).

## Broker selection and client ids

The order is `--broker`, else `config.ini [mqtt]`, then `127.0.0.1:1883`; never a public broker (`exchange_bus.py:103-114`). The agent tries each with a 2.5 s TCP connect; `mqtt_db_manager.py --listen` takes the first. Client ids: `BareMetal_Exchange_<device-id>` (default `console_master`), `BareMetal_DB_Logger`, `apk_retained_status_sweep`, `apk_retained_status_clear`.

## Retained cleanup (`clear-retained-status.py`)

It reads `<manager>/status` and `<manager>/config` for the fourteen old manager topics, and the old `APK.audio/System/Heartbeat`. `--clear` publishes an empty retained payload at QoS 1, only to messages of the old agent's shape (`:50-91`). Exit 1 if any stay.

## Configuration (`config.ini`)

| Key | Default | Meaning |
|---|---|---|
| `[mqtt] host`, `tcp_port` | `127.0.0.1`, 1883 | broker, tried before loopback |
| `[database] log_retention_days` | 30 | 0 keeps all |
| `[database] batch_write_size` | 100 | rows that force a commit |
| `[database] ignore_topics` | trunk simulator filters | MQTT filters that the record leaves out |

## Environment

`APK_MQTT_USERNAME`, `APK_MQTT_PASSWORD` (both or neither), `APK_MQTT_DB`, `APK_MQTT_DB_COMMIT_S` (1.0), `APK_TELEMETRY_PORT`, `APK_IMAGE_REV`.

`APK_MQTT_DB` replaces the default database `mqtt_exchange.db` beside the scripts. The writer uses WAL mode (`mqtt_db_manager.py:49-50`, `:115-116`). The store prunes at start and each hour (`:60-68`, `:146-163`). Python needs `paho-mqtt>=1.6` (`requirements.txt`).

## SQLite schema (`mqtt_db_manager.py:168`)

| Table | Columns |
|---|---|
| `mqtt_logs` | id, topic, payload, qos, retain, received_at |
| `manager_configs` | manager_id (key), topic, config_json, updated_at |
| `telemetry_history` | id, device_id, sensor_name, value, unit, timestamp |

A JSON object on `.../config` updates `manager_configs`; the key is its `manager` field, else the parent topic segment. Each numeric field on `.../telemetry` adds a `telemetry_history` row with `device_id` (else `unknown`) and unit `raw` (`mqtt_db_manager.py:232-247`). A payload that is not UTF-8 is not stored (`:286-292`). Indexes: `idx_topic`, `idx_telemetry_sensor` (`:208-209`). `ignore_topics` takes one filter per line or comma; `$` topics match only a filter that names them (`:71-87`).

## Install contract

The host copies the whole folder, installs `requirements.txt` and restarts both scripts always. The one host is `NODE.BareMetal` (`/app/BareMetal/Storage:MQTT`, `agents.json` entries `mqtt-exchange` and `mqtt-store`).

## Audit coverage

Line-by-line audit, 2026-12-24.

Files read: `exchange_bus.py`, `loopback_telemetry.py`, `mqtt_agent.py`, `mqtt_db_manager.py`, `clear-retained-status.py`, `config.ini`, `requirements.txt`, `check.sh`, `test/check-*.py`. Comment and blank lines were filtered out, so comment text was not audited.

First-party files not read: `README.md`, `.gitignore`.
