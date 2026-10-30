# Principles — DATABUS.agent.MQTT

The principles this agent keeps, each pointed at the code that keeps it. Ecosystem rules are not copied
here: see the APK.audio root `Documentation/🏛Philosophy/` — `Bare Metal/readme.Bare Metal.md`,
`Dockers/readme.Dockers.md` and `Doctrine/readme.Refusal over fabrication.md`.

← [Wiki home](../README.md)

## Speak only in your own namespace

`System/Protocols/{token}/config` belongs to the process running that token. The agent skips those ten
managers instead of overwriting them — `owns_config_topic()` and the skip in `publish_all_managers()`
(`mqtt_agent.py:128`, `:188`), guarded by `test/check-manager-config-topics.py`.

## Do not claim what you do not run

- No per-manager `status` is published: a `config` says *this could exist*, nothing more
  (`publish_all_managers()`). The retained statuses an older version left are removed by
  `clear-retained-status.py --clear`, and only when `--clear` is typed.
- No `{base}/+/+/control` subscription: a probe's `control` topic belongs to the probe's own process
  (PLUGIN.DESKTOP_MONITOR, PLUGIN.SPACENAVIGATOR). The old subscription printed "Executed" while executing
  nothing — `on_connect()` (`mqtt_agent.py:171`).

## Unreachable is dead — the bus says so without the dead process's help

The retained `ONLINE` heartbeat is paired with a retained `OFFLINE` Last Will set before `connect()`
(`run()`, `mqtt_agent.py:320`), so a crash or `kill -9` flips `{base}/Heartbeat` to `OFFLINE`. A clean
Ctrl-C publishes `OFFLINE` itself, because a clean DISCONNECT does not fire a will.

**Where it still falls short:** the heartbeat is published once per connect, not periodically, so its
`timestamp` cannot be used to judge freshness; liveness rests entirely on the will.

## No silent failover to a public broker

Configured broker, then loopback, then nothing — `MQTT_BROKERS` (`mqtt_agent.py:48`). `public_brokers`
in `config.ini` is empty and unread.

## Synthetic data is opt-in and named so

Fake telemetry exists only behind `--demo`, and says so when it runs — `publish_telemetry_loop()`
(`mqtt_agent.py:264`).

## Persist the one file that is state

`APK_MQTT_DB` moves the database onto the node's state volume instead of mounting a volume over the
source directory, whose name holds a colon — `DATABASE_FILE` (`mqtt_db_manager.py:44`).

## Cheap at idle

One open writer connection, WAL, commits batched every `APK_MQTT_DB_COMMIT_S` (default 1 s) or 500 rows —
`COMMIT_EVERY_S` / `log_message()` / `start_flusher()` (`mqtt_db_manager.py:55`, `:148`, `:84`).

**Where it breaks:** `mqtt_logs` has no retention or delete path; `log_retention_days` in `config.ini` is
inert, so the file grows for as long as the node runs.

## Tests never touch the runtime store

`test/check-store-roundtrip.py` works in a temp directory and asserts the runtime file was not touched; it
calls `flush()` before every raw read, because a second connection sees only committed rows.
