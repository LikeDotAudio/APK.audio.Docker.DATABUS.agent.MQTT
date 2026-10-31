# Architecture — DATABUS.agent.MQTT

How to use it and how it works inside. Topics in full are in [CONTRACTS.md](../CONTRACTS.md).

← [Wiki home](../README.md)

## Where it runs

Not in a container of its own. `NODE.BareMetal`'s Dockerfile copies this repository to
`/app/BareMetal/Storage:MQTT`, and `PODS/POD.THICK/NODE.BareMetal/SRC/agents.json` starts two agents:

| Agent id | argv | What it is |
|---|---|---|
| `mqtt-exchange` | `python3 /app/BareMetal/Storage:MQTT/mqtt_agent.py` | announces the node's manager registry |
| `mqtt-store` | `python3 /app/BareMetal/Storage:MQTT/mqtt_db_manager.py --listen` | records every bus message into SQLite |

## `mqtt_agent.py` — the exchange

1. `load_config()` reads `config.ini`: only `[mqtt] host`, `[mqtt] tcp_port`, `[topics] base`.
2. `find_working_broker()` TCP-probes `MQTT_BROKERS` (configured, then `127.0.0.1:1883`), or the
   `--broker/--port` given; falls back to loopback.
3. `run()` sets the retained Last Will — the heartbeat document with `status: OFFLINE` — on
   `{base}/Heartbeat`, connects, and starts the paho network loop.
4. `on_connect()` → `publish_all_managers()`: retained `status: ONLINE` heartbeat, then a retained
   `<topic>/config` for each `MANAGERS` entry outside `APK.audio/System/Protocols/` (four today). It
   subscribes to nothing.
5. `publish_telemetry_loop()` idles, or with `--demo` publishes synthetic ESP32/HAL_Fader telemetry every 1.5 s.

`--dry-run` loads the registry and exits without a broker.

## `mqtt_db_manager.py` — the store

- `MqttDatabaseManager` opens `$APK_MQTT_DB` (in the image `/var/lib/apkaudio/mqtt_exchange.db`), else
  `mqtt_exchange.db` beside the script. `init_database()` creates `mqtt_logs`, `manager_configs`,
  `telemetry_history` and two indexes.
- `MqttDatabaseSubscriber` subscribes to `#`; `on_message()` → `log_message()`: every message into
  `mqtt_logs`; a JSON object on `…/config` upserts `manager_configs` (key: `manager` field, else the
  topic's second-last segment); a JSON object on `…/telemetry` adds one `telemetry_history` row per
  numeric field (`device_id` field, else `unknown`).
- Writes go through one connection; `start_flusher()` commits every `APK_MQTT_DB_COMMIT_S` s, and
  `log_message()` commits at once after 500 pending rows. `query_recent_logs()` flushes first.
- CLI: `--init` (schema only), `--listen`, `--query` (last 20 rows).

## `clear-retained-status.py`

`--list` shows retained `<manager>/status` topics; no flag is a dry run; `--clear` publishes a
zero-length retained payload to each, for `MANAGERS` entries only.

## No Rust crate

There was one, `apkaudio-plugin-storage-mqtt` (`Cargo.toml`, `src/main.rs`), that only printed its name
and was built into no image. It was removed under the no-dead-code rule (LOOSE-stub-crates); both agents
are Python.

## Files

| Path | Role |
|---|---|
| `mqtt_agent.py` | exchange agent |
| `mqtt_db_manager.py` | SQLite store and `#` logger |
| `clear-retained-status.py` | one-off retained-status cleaner |
| `config.ini` | broker host/port and topic base (other keys inert) |
| `test/check-manager-config-topics.py` | never writes `System/Protocols/{token}/config` |
| `test/check-store-roundtrip.py` | schema and promotion round trip, temp DB, no broker |
