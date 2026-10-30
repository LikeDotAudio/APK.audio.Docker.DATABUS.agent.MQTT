# 💾 DATABUS.agent.MQTT — the BareMetal node's MQTT exchange and SQLite store

Two Python agents that run **inside the BareMetal node container**, not in a container of their own:
`mqtt_agent.py` announces the node's manager registry on the bus, and `mqtt_db_manager.py --listen` records
every bus message into a local SQLite file. There is no `Docker/` here: `NODE.BareMetal`'s Dockerfile copies
this whole repository to `/app/BareMetal/Storage:MQTT` and its `agents.json` starts both scripts.

| | |
|---|---|
| **Family** | DATABUS — what moves |
| **Category** | Bus agent (Python, paho-mqtt) + local store (SQLite); a stub Rust crate |
| **Pipeline Stage** | Transport → local record: a node-side tape of the bus, beside (not instead of) `Broker-SqlCapture`'s SQL delta capture |
| **Web Portal Entry** | None. No port, no HTTP |
| **Runs as** | agents `mqtt-exchange` and `mqtt-store` in `PODS/POD.THICK/NODE.BareMetal/SRC/agents.json` |
| **Pod** | `PODS/POD.databus/` |

**Wiki:** [Documentation/README.md](Documentation/README.md) — principles, architecture, delivery.

## Files

| Path | What it does |
|---|---|
| `mqtt_agent.py` | Connects to `[mqtt] host:tcp_port` from `config.ini`, then `127.0.0.1:1883` — **no public fallback**. Sets a retained Last Will (`status: OFFLINE`) on `{base}/Heartbeat`, then on connect publishes a retained `status: ONLINE` heartbeat there and a retained `<topic>/config` for each of its 14 `MANAGERS` **outside** `APK.audio/System/Protocols/` (4 today: ESP32_Beskar2d2, HAL_Fader, MonitorProbes/LinuxDesktop, HID/SpaceNavigator). It subscribes to nothing: a `<probe>/control` topic belongs to the process that runs the probe. `--dry-run` checks the registry without a broker; `--demo` turns on **synthetic** telemetry (off by default) |
| `mqtt_db_manager.py` | `--init` builds the schema; `--listen` subscribes to `#` and logs every message to `mqtt_logs`, promotes `/config` payloads into `manager_configs` and numeric telemetry into `telemetry_history`; `--query` prints recent rows. File: `$APK_MQTT_DB`, else `mqtt_exchange.db` beside the script. Commits batched (`APK_MQTT_DB_COMMIT_S`, default 1 s, or 500 rows) |
| `clear-retained-status.py` | `--list` / dry run / `--clear`: removes the stale retained `<manager>/status` topics an older version of the agent left on the broker |
| `config.ini` | Only `[mqtt] host`, `[mqtt] tcp_port` and `[topics] base` are read. `ws_port`, `client_id`, `qos`, `control_sub`, `[database]` and `[hardware_managers]` are inert |
| `Cargo.toml`, `src/main.rs` | `apkaudio-plugin-storage-mqtt`: its own workspace, depends on `apkaudio-contracts`, and today only prints its name |
| `test/check-manager-config-topics.py` | Asserts the agent never writes `System/Protocols/{token}/config` |
| `test/check-store-roundtrip.py` | Schema round trip in a temp DB, no broker |

In the BareMetal image `APK_MQTT_DB=/var/lib/apkaudio/mqtt_exchange.db` (the state volume), because compose
cannot mount a volume on a path containing `:`.

## Run (on a checkout)

```sh
pip install paho-mqtt                       # the only dependency
python3 mqtt_agent.py --dry-run             # registry check, no broker
python3 mqtt_agent.py [--broker H] [--port N] [--device-id ID] [--demo]
python3 mqtt_db_manager.py --init|--listen|--query [--broker H] [--port N]
python3 clear-retained-status.py --list
cargo run                                   # the stub crate
```

## Testing

Measured 2026-10-30:

- `python3 test/check-manager-config-topics.py` — passes.
- `python3 test/check-store-roundtrip.py` — 13 checks pass (each raw read calls `flush()` first: the
  store batches commits, so an unflushed second connection reads back empty).
- Last Will, against the live broker in a scratch namespace: retained heartbeat reads `ONLINE` while the
  agent runs and `OFFLINE` one second after `kill -9`.
- `python3 mqtt_agent.py --dry-run` — "Registered 14 manager topics".
- `cargo run` — builds and prints `APK.audio BareMetal Plugin: Storage MQTT`.

## Philosophy

What this code actually does, and where:

- **Speak only in your own namespace.** `{token}/config` under `System/Protocols/` belongs to the process
  running that protocol, so the agent skips those 10 managers rather than overwrite them —
  `owns_config_topic()` in `mqtt_agent.py`, guarded by `test/check-manager-config-topics.py`.
- **No status for what you do not run.** The agent publishes no per-manager `status`; the old retained
  ones are cleaned by `clear-retained-status.py`, and only with `--clear` typed.
- **No silent failover to a public broker.** Configured broker, then loopback, then nothing; the public
  list in `config.ini` is empty and unread — `MQTT_BROKERS` in `mqtt_agent.py`.
- **Synthetic data is opt-in and named so.** Fake telemetry exists only behind `--demo`, and says so when
  it runs — `publish_telemetry_loop()`.
- **Persist the one file that is state.** `APK_MQTT_DB` moves the database to the state volume instead of
  mounting over the source — `mqtt_db_manager.py` header.
- **Cheap at idle.** One open SQLite connection, batched commits, WAL — `mqtt_db_manager.py`
  (`COMMIT_EVERY_S`).
- **Tests never touch the runtime store.** The round trip runs in a temp DB and asserts the real file was
  not touched — `test/check-store-roundtrip.py`.

## Roadmap

No plans live here. Open work for this agent is on the ecosystem roadmap,
`Documentation/🛣Roadmap/roadmap.htm` in the APK.audio repository.

<!-- wiki:smoke -->
**Smoke test** — ✅ PASS 1/1 since 2026-10-30 12:51 EDT — [results](Documentation/%F0%9F%A7%A9Manual%20and%20Artifacts/SMOKE.md)
<!-- /wiki:smoke -->
