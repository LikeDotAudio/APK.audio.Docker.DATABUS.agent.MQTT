# Principles — DATABUS.agent.MQTT

The principles this agent keeps, each pointed at the code that keeps it. Ecosystem rules are not copied
here: see the APK.audio root `Documentation/🏛Philosophy/`.

← [Wiki home](../README.md)

## Speak only in your own namespace

`System/Protocols/{token}/config` belongs to the process running that token. The agent runs no manager, so it
writes no `/config` at all: `owns_config_topic()` (`mqtt_agent.py:60`), guarded by
`test/check-manager-config-topics.py`.

## Do not claim what you do not run

- No per-manager `status` is published (`publish_heartbeat()`, `mqtt_agent.py:187`). The retained statuses an
  older version left are removed by `clear-retained-status.py --clear`, only when `--clear` is typed.
- No `control` subscription: the old one printed "Executed" while executing nothing (`on_connect()`,
  `mqtt_agent.py:150`).

## Read the roster, do not declare it

Plugins describe themselves at `incoming/api`; the agent reports what it saw (`on_message()`, `:169`).

## Unreachable is dead — the bus says so without the dead process's help

The retained online heartbeat, sent every 10 s, is paired with a retained offline Last Will set before the
connect (`run()`, `mqtt_agent.py:289`, `:303`). A clean stop publishes `offline` itself.

## No silent failover

Configured broker, then loopback, never a public one (`exchange_bus.broker_candidates()`). A broker named with
`--broker` is retried and never swapped for another (`find_working_broker()`, `mqtt_agent.py:118`).

## A broker that is down is not fatal

Both agents use `connect_async`, so paho retries and the loopback reads `running`.

## Synthetic data is opt-in and named so

Fake telemetry exists only behind `--demo`, and says so when it runs (`publish_telemetry_loop()`, `:245`).

## Persist the one file that is state

`APK_MQTT_DB` moves the database to the state volume, because the source folder name holds a colon
(`mqtt_db_manager.py`, comment above `DATABASE_FILE`).

## Cheap at idle, bounded on disk

One writer connection, WAL, commits batched (`APK_MQTT_DB_COMMIT_S`, `batch_write_size`); rows older than
`log_retention_days` are pruned at start and hourly (`prune()`, `mqtt_db_manager.py:146`). Which topics stay
out is configuration, not code (`ignore_topics`, ROAD-3457).

## Tests never touch the runtime store

`test/check-store-roundtrip.py` works in a temporary directory and asserts the runtime file was not touched.
