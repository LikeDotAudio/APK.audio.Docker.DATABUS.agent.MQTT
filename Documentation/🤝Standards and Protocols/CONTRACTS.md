# Contracts: DATABUS.agent.MQTT

`exchange_bus.py` takes the topic root, the `incoming/api` names and the login rule from `apkaudio_contracts`.

## MQTT

| Direction | Topic | QoS, retain | Payload | Kept at |
|---|---|---|---|---|
| publish | `APK.audio/System/Agents/BareMetal_MQTT_Exchange` | 1, retained; every 10 s | AgentHeartbeat (below) | `mqtt_agent.py:187`, `:234` |
| will | the same topic | retained | the same with `status: offline` and empty roster | `mqtt_agent.py:303` |
| subscribe | `APK.audio/System/Protocols/+/incoming/api` | 1 | plugin self-description; empty payload removes it | `mqtt_agent.py:150`-`:185` |
| publish (`--demo` only) | `APK.audio/System/BareMetal/...` telemetry | not retained | synthetic numbers | `mqtt_agent.py:245` |
| subscribe (store) | `#` | | every message | `mqtt_db_manager.py:276` |

The agent writes no `<manager>/config` and no `/status` (`mqtt_agent.py:60`). It subscribes to no `control` topic.

AgentHeartbeat: `schemaVersion`, `agent`, `status`, `startedAt`, `lastBeat`, `host`, `pid`, plus `device_id`, `broker`, `contract_version`, `active_managers`, `managers` (`{token: {name, version, contract_version}}`). The shape is in `contracts/src/heartbeat.ts`; `test/check-heartbeat.py` holds it.

## Loopback HTTP (`loopback_telemetry.py`)

`GET /status` and `GET /telemetry` on `127.0.0.1` only. Port from `--telemetry-port`, else `APK_TELEMETRY_PORT`; neither means no server. The node sets 8236 (exchange) and 8237 (store).

Counters: `packets_received`, `messages_published`, `publish_failures`, `unread_config_keys` (`:47`).

## Command line

| Script | Options |
|---|---|
| `mqtt_agent.py` | `--broker`, `--port`, `--device-id`, `--telemetry-port`, `--dry-run`, `--demo` |
| `mqtt_db_manager.py` | `--init`, `--listen`, `--query`, `--broker`, `--port`, `--telemetry-port` |
| `clear-retained-status.py` | `--host`, `--port`, `--list`, `--clear` |

## Configuration (`config.ini`)

| Key | Default | Meaning |
|---|---|---|
| `[mqtt] host`, `tcp_port` | `127.0.0.1`, 1883 | broker, tried before loopback |
| `[database] log_retention_days` | 30 | 0 keeps all |
| `[database] batch_write_size` | 100 | rows that force a commit |
| `[database] ignore_topics` | trunk simulator filters | MQTT filters that the record leaves out |

## Environment

`APK_MQTT_USERNAME`, `APK_MQTT_PASSWORD` (both or neither), `APK_MQTT_DB`, `APK_MQTT_DB_COMMIT_S` (1.0), `APK_TELEMETRY_PORT`.

## SQLite schema (`mqtt_db_manager.py:168`)

| Table | Columns |
|---|---|
| `mqtt_logs` | id, topic, payload, qos, retain, received_at |
| `manager_configs` | manager_id (key), topic, config_json, updated_at |
| `telemetry_history` | id, device_id, sensor_name, value, unit, timestamp |

A JSON object on `.../config` updates `manager_configs`. Each numeric field on `.../telemetry` adds a `telemetry_history` row.

## Install contract

The host copies the whole folder, installs `requirements.txt` and restarts both scripts always. The one host is `NODE.BareMetal` (`/app/BareMetal/Storage:MQTT`, `agents.json` entries `mqtt-exchange` and `mqtt-store`).
