# Manual: DATABUS.agent.MQTT

This manual is in Simplified Technical English (ASD-STE100).

## Purpose

This repository holds two Python agents of the BareMetal node. `mqtt_agent.py` publishes a heartbeat with the list of plugins that describe themselves. `mqtt_db_manager.py` records bus messages in a SQLite file.

The repository has no container and no screen. The node starts the agents.

## Before you start

- You need Python 3.8 or later.
- Install the dependency with `pip install -r requirements.txt`.
- You need an MQTT broker. The default is `127.0.0.1:1883`.
- If the broker asks for a login, set `APK_MQTT_USERNAME` and `APK_MQTT_PASSWORD`.

CAUTION: Do not write a password into `config.ini`.

## Check the code first

1. Run `python3 mqtt_agent.py --dry-run`.
2. Run `./check.sh`.

No broker is necessary.

![Dry run of the exchange agent](../%F0%9F%93%B8Shots/dry-run.png)

*Real output of `python3 mqtt_agent.py --dry-run`.*

![Result of check.sh](../%F0%9F%93%B8Shots/check.png)

*Real output of `./check.sh`.*

## Start the exchange agent

1. Run `python3 mqtt_agent.py`.
2. Read the lines that show the broker it found.
3. Stop it with Ctrl-C.

Add `--broker` and `--port` to name a broker. The agent keeps trying that broker. It does not move to another broker.

WARNING: The option `--demo` publishes false telemetry. Do not use it on a working bus.

## Start the store

1. Run `python3 mqtt_db_manager.py --init` one time.
2. Run `python3 mqtt_db_manager.py --listen`.
3. Run `python3 mqtt_db_manager.py --query` to see the last 20 rows.

The database file is `mqtt_exchange.db` beside the script, or the path in `APK_MQTT_DB`.

## Remove old retained messages

1. Run `python3 clear-retained-status.py --list`.
2. Run it with no option to see the items that it will remove.
3. Run it with `--clear` to remove the messages.

CAUTION: The option `--clear` changes the retained data on the broker.

## Troubleshooting

| Problem | Cause | Action |
|---|---|---|
| The heartbeat shows `offline` | The agent stopped or died | Start the agent again |
| The agent prints "unreachable" | The broker is down | Start the broker; the agent connects by itself |
| The roster is empty | No plugin published `incoming/api` | Start a plugin |
| The database grows | `log_retention_days` is 0 or too large | Set a smaller value in `config.ini` |
| A topic is not recorded | It matches `ignore_topics` | Remove the filter in `config.ini` |

## Limits

- The agent reports only what plugins say about themselves.
- The store keeps rows for 30 days by default.
- A crash can lose about one second of the record.
