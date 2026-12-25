# 💾 DATABUS.agent.MQTT — the BareMetal node's MQTT exchange and SQLite store

**Documentation:** [Manual](Documentation/%F0%9F%A7%A9Manual%20and%20Artifacts/MANUAL.md) · [Contracts](Documentation/%F0%9F%A4%9DStandards%20and%20Protocols/CONTRACTS.md) · [Character](Documentation/%F0%9F%8F%9BPhilosophy/CHARACTER.md) · [Ideas](Documentation/%F0%9F%92%A1Notes%20and%20Ideas/DEVELOPMENT-IDEAS.md)

Two Python agents that run **inside the BareMetal node container**, not in a container of their own:
`mqtt_agent.py` publishes the node's retained heartbeat with the roster of plugins it has seen describe themselves, and `mqtt_db_manager.py --listen` records
every bus message into a local SQLite file. There is no `Docker/` here: `NODE.BareMetal`'s Dockerfile copies
this whole repository to `/app/BareMetal/Storage:MQTT` and its `agents.json` starts both scripts.

| | |
|---|---|
| **Family** | DATABUS — what moves |
| **Category** | Bus agent (Python, paho-mqtt) + local store (SQLite) |
| **Pipeline Stage** | Transport → local record: a node-side tape of the bus, beside (not instead of) `Broker-SqlCapture`'s SQL delta capture |
| **Web Portal Entry** | None. No port, no HTTP |
| **Runs as** | agents `mqtt-exchange` and `mqtt-store` in `PODS/POD.THICK/NODE.BareMetal/SRC/agents.json` |
| **Pod** | `PODS/POD.databus/` |

**Wiki:** [Documentation/README.md](Documentation/README.md) — principles, architecture, delivery.

## Files

| Path | What it does |
|---|---|
| `exchange_bus.py` | What the scripts share: `config.ini`, `apkaudio_contracts` (topic root, `incoming/api` leaves, `broker_auth`), the broker list (configured, then `127.0.0.1:1883` — **no public fallback**) and one paho constructor that applies `APK_MQTT_USERNAME`/`APK_MQTT_PASSWORD` |
| `mqtt_agent.py` | Sets a retained Last Will (`status: offline`) on `APK.audio/System/Agents/BareMetal_MQTT_Exchange`, subscribes to `APK.audio/System/Protocols/+/incoming/api`, and publishes a retained AgentHeartbeat (`status: online`, every 10 s) carrying `managers` — the plugins that described themselves there — and `contract_version`. **No manager table**, and it writes no `<manager>/config` or `/status`: it runs none of them. `--dry-run` without a broker; `--demo` turns on **synthetic** telemetry (off by default) |
| `mqtt_db_manager.py` | `--init` builds the schema; `--listen` subscribes to `#` and logs every message to `mqtt_logs` (except topics matching a `[database] ignore_topics` filter), promotes `/config` payloads into `manager_configs` and numeric telemetry into `telemetry_history`; `--query` prints recent rows. File: `$APK_MQTT_DB`, else `mqtt_exchange.db` beside the script. Commits batched (`APK_MQTT_DB_COMMIT_S`, default 1 s, or `[database] batch_write_size` rows); rows older than `[database] log_retention_days` are pruned at start and hourly |
| `loopback_telemetry.py` | `GET /status` + `GET /telemetry` on 127.0.0.1 for both agents — the Python runner's documents, the state word from `apkaudio_contracts.baremetal_telemetry` (ROAD-3452). Port: `--telemetry-port`, else `$APK_TELEMETRY_PORT` (NODE.BareMetal's supervisor sets it from `agents.json` `telemetry.port`: mqtt-exchange 8236, mqtt-store 8237); neither = not served. Counters: `packets_received` (exchange: `incoming/api` documents taken into the roster; store: rows written to `mqtt_logs`, ignored topics excluded), `messages_published` / `publish_failures` (paho rc), `unread_config_keys` (keys in `config.ini` nothing here reads) |
| `clear-retained-status.py` | `--list` / dry run / `--clear`: removes the stale retained `/status` and `/config` an older version of the agent left on the broker (its own shape only) |
| `config.ini` | `[mqtt] host`, `tcp_port`; `[database] log_retention_days`, `batch_write_size`, `ignore_topics` (MQTT filters left out of the record; seeded with the Trunk-Caster sim's `line`/`ack`/`voice1`/`voice5`, ROAD-3457). Every key is read |
| `requirements.txt` | paho-mqtt |
| `check.sh` | every check, one command, no broker |
| `test/check-manager-config-topics.py` | No `/config` written anywhere, no `MANAGERS` table, heartbeat only |
| `test/check-heartbeat.py` | AgentHeartbeat shape (rules proven against the contracts' vectors), topic, beat interval, roster from `incoming/api`, retraction, Last Will |
| `test/check-loopback-telemetry.py` | Both loopbacks answer, key for key; what each counter counts; running → serving → failed by contracts' rule — free port, temp DB, no broker |
| `test/check-store-roundtrip.py` | Schema, promotion, batch size, retention, credentials — temp DB, no broker |

In the BareMetal image `APK_MQTT_DB=/var/lib/apkaudio/mqtt_exchange.db` (the state volume), because compose
cannot mount a volume on a path containing `:`.

## Run (on a checkout)

```sh
pip install -r requirements.txt             # paho-mqtt, the only dependency
python3 mqtt_agent.py --dry-run             # no broker
python3 mqtt_agent.py [--broker H] [--port N] [--device-id ID] [--telemetry-port P] [--demo]
python3 mqtt_db_manager.py --init|--listen|--query [--broker H] [--port N] [--telemetry-port P]
python3 clear-retained-status.py --list
APK_MQTT_USERNAME=… APK_MQTT_PASSWORD=… python3 mqtt_agent.py   # on an authenticated broker
```

The install contract for any host (files, environment, entry points) is in
[ARCHITECTURE.md](Documentation/%F0%9F%A7%A9Manual%20and%20Artifacts/ARCHITECTURE.md#install-contract-who-may-run-this-and-how).

## Testing

`./check.sh` — py_compile, `--dry-run`, and the four `test/check-*.py` (measured 2026-11-01: 0 failed).
A broker that is down at start no longer exits either agent: both connect with `connect_async` and paho retries,
so the loopback reads `running` (alive, nothing taken) until traffic arrives — checked 2026-11-01 in an
isolated network namespace (`unshare -rn`) with `--port 1`.
The Last Will was also verified by hand against the live broker in a scratch namespace: retained heartbeat
read `ONLINE` while the agent ran and `OFFLINE` one second after `kill -9` (measured before the heartbeat
became an AgentHeartbeat; the will is registered the same way).

## Philosophy

What this code actually does, and where:

- **Speak only for yourself.** `{token}/config` under `System/Protocols/` belongs to the process running that
  protocol, and the agent runs no manager anywhere, so it writes no `/config` at all — guarded by
  `test/check-manager-config-topics.py`.
- **No status for what you do not run.** The agent publishes no per-manager `status`; the old retained
  ones are cleaned by `clear-retained-status.py`, and only with `--clear` typed.
- **No silent failover to a public broker.** Configured broker, then loopback, then nothing —
  `exchange_bus.broker_candidates()`.
- **Read the roster, do not declare it.** Plugins describe themselves at `incoming/api`; the agent reports
  what it saw and publishes nothing on their behalf — `mqtt_agent.py` `on_message()`.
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
