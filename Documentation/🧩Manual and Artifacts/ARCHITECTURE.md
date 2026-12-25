# Architecture — DATABUS.agent.MQTT

How to use it and how it works inside. Topics in full are in [CONTRACTS.md](../%F0%9F%A4%9DStandards%20and%20Protocols/CONTRACTS.md).

← [Wiki home](../README.md)

## Where it runs

Not in a container of its own. `NODE.BareMetal`'s Dockerfile copies this repository to
`/app/BareMetal/Storage:MQTT`, and `PODS/POD.THICK/NODE.BareMetal/SRC/agents.json` starts two agents:

| Agent id | argv | What it is |
|---|---|---|
| `mqtt-exchange` | `python3 /app/BareMetal/Storage:MQTT/mqtt_agent.py` | the node's retained heartbeat, carrying the plugin roster it has seen on the bus |
| `mqtt-store` | `python3 /app/BareMetal/Storage:MQTT/mqtt_db_manager.py --listen` | records every bus message into SQLite |

## `exchange_bus.py` — what the three scripts share

`load_config()`, `contracts()` (installed `apkaudio_contracts`, else the nearest ancestor
`contracts/python` — the monorepo root in a checkout, `/app/BareMetal` in the node image), the topic roots
`ROOT`/`SYSTEM`/`PROTOCOLS`/`HEARTBEAT_TOPIC`/`API_FILTER` from the contracts, `broker_candidates()`
(explicit, then `[mqtt] host:tcp_port`, then loopback — never public), `credentials()`
(`APK_MQTT_USERNAME`/`APK_MQTT_PASSWORD`, both or anonymous, via `apkaudio_contracts.broker_auth`) and
`new_client()` (either paho callback API, credentials applied). It imports none of the scripts.

## `mqtt_agent.py` — the exchange

1. `find_working_broker()` TCP-probes `exchange_bus.broker_candidates()`, or the `--broker/--port` given;
   falls back to loopback.
2. `run()` builds the client with `exchange_bus.new_client()`, sets the retained Last Will — the
   AgentHeartbeat with `status: offline`, `lastBeat` = connect time and an empty roster — on
   `APK.audio/System/Agents/BareMetal_MQTT_Exchange` (the contracts' `agents` family), connects, and
   starts the paho loop.
3. `on_connect()` subscribes to `APK.audio/System/Protocols/+/incoming/api` and publishes the retained
   online AgentHeartbeat, then re-publishes it every `BEAT_INTERVAL_S` (10 s, the contracts'
   `BEAT_INTERVAL_MS`) from `beat_loop()`. There is **no manager table**: every plugin's retained self-description replays on
   subscribe, `on_message()` adds it to `roster` (an empty retained payload removes it), and the heartbeat
   is republished whenever the set of tokens changes. It writes no `<manager>/config` and no `/status`.
4. `publish_telemetry_loop()` idles, or with `--demo` publishes synthetic ESP32/HAL_Fader telemetry every 1.5 s.

`--dry-run` prints the filter, heartbeat topic and broker list and exits without a broker.

## `mqtt_db_manager.py` — the store

- `MqttDatabaseManager` opens `$APK_MQTT_DB` (in the image `/var/lib/apkaudio/mqtt_exchange.db`), else
  `mqtt_exchange.db` beside the script. `init_database()` creates `mqtt_logs`, `manager_configs`,
  `telemetry_history` and two indexes.
- `MqttDatabaseSubscriber` subscribes to `#`; `on_message()` → `log_message()`: every message into
  `mqtt_logs`; a JSON object on `…/config` upserts `manager_configs` (key: `manager` field, else the
  topic's second-last segment); a JSON object on `…/telemetry` adds one `telemetry_history` row per
  numeric field (`device_id` field, else `unknown`).
- Writes go through one connection; `start_flusher()` commits every `APK_MQTT_DB_COMMIT_S` s, and
  `log_message()` commits at once after `[database] batch_write_size` pending rows. `query_recent_logs()`
  flushes first.
- `prune()` deletes `mqtt_logs` and `telemetry_history` rows older than `[database] log_retention_days`
  (0 keeps everything) when the logger starts and then hourly from the flusher; `manager_configs` holds the
  latest document per manager and is never pruned.
- CLI: `--init` (schema only), `--listen`, `--query` (last 20 rows). `--broker/--port` default to
  `config.ini [mqtt]`.

## `clear-retained-status.py`

`--list` shows what older versions of the agent left retained; no flag is a dry run; `--clear` publishes a
zero-length retained payload to each. It looks only at the `/status` and `/config` of the fourteen topics the
old manager table named (`LEGACY_MANAGER_TOPICS`, kept as history, not as a roster) and clears a `/config`
only when it has the old agent's own `{"source": "APK:BareMetal", "manager": …}` shape. It no longer imports
`mqtt_agent`.

## No Rust crate

There was one, `apkaudio-plugin-storage-mqtt` (`Cargo.toml`, `src/main.rs`), that only printed its name
and was built into no image. It was removed under the no-dead-code rule (LOOSE-stub-crates); both agents
are Python.

## Install contract (who may run this, and how)

This repository has no image of its own, on purpose: its two agents are roster agents of the node
supervisor, which restarts them and owns their state volume. Any host that runs them must provide:

| What | Value |
|---|---|
| Files | this whole folder, scripts side by side (`exchange_bus.py` is imported from the script directory) |
| Python | 3.8+, `pip install -r requirements.txt` (paho-mqtt) |
| Contracts | `apkaudio_contracts` importable, or `contracts/python/apkaudio_contracts` in an ancestor directory (optional: without it the literal `APK.audio` root and the same credential rule apply) |
| Environment | `APK_MQTT_DB` (database path; a volume path in a container), `APK_MQTT_USERNAME`/`APK_MQTT_PASSWORD` (optional, both or neither), `APK_MQTT_DB_COMMIT_S` (optional) |
| Entry points | `mqtt_agent.py [--broker H --port N --device-id ID]`, `mqtt_db_manager.py --listen [--broker H --port N]` |
| Restart | always; both are long-running and reconnect through paho |

NODE.BareMetal is the one host today (`COPY ["PODS/POD.databus/DATABUS.agent.MQTT", "./BareMetal/Storage:MQTT"]`,
`APK_MQTT_DB=/var/lib/apkaudio/mqtt_exchange.db`, agents `mqtt-exchange` and `mqtt-store` in `agents.json`).

## Files

| Path | Role |
|---|---|
| `exchange_bus.py` | shared config, contracts, broker list, credentials, client constructor |
| `mqtt_agent.py` | exchange agent: heartbeat + roster read from `incoming/api` |
| `mqtt_db_manager.py` | SQLite store and `#` logger, with retention |
| `clear-retained-status.py` | one-off cleaner for the old agent's retained `/status` and `/config` |
| `config.ini` | `[mqtt] host/tcp_port`, `[database] log_retention_days/batch_write_size` — every key read |
| `requirements.txt` | paho-mqtt |
| `check.sh` | every check below, one command |
| `test/check-manager-config-topics.py` | writes no `/config` anywhere, no `MANAGERS` table, heartbeat only |
| `test/check-heartbeat.py` | heartbeat shape; roster from `incoming/api`; retraction; Last Will |
| `loopback_telemetry.py` | `GET /status` and `/telemetry` on 127.0.0.1 |
| `test/check-loopback-telemetry.py` | both loopbacks answer; each counter counts |
| `test/check-store-roundtrip.py` | schema, promotion, `batch_write_size`, retention, credentials — temp DB, no broker |

- No CI workflow (the root CI verifies nothing on purpose); `./check.sh` is the command, run before a push.
- The image is rebuilt by hand; nothing rebuilds BareMetal when this repo changes.
- The Last Will was verified by hand against a live broker (scratch namespace, `kill -9`); its payload shape
  is pinned by `test/check-heartbeat.py`.
