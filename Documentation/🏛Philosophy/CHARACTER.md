# Character: DATABUS.agent.MQTT

This agent says little, and only about itself. Its history is a long correction of claims it could not back.

## What it cares about

- **Truth on the bus.** A retained `ONLINE` for a manager it did not run "was a standing false claim (PLAN-06.03)" (`mqtt_agent.py`).
- **No disclosure.** A silent failover to a public broker "turns a local outage into a disclosure, at the moment you are least likely to be watching" (`config.ini`).
- **Cheap idle.** The logger once committed per message; that was "the node's single largest cost (1.2 % of a core, measured 2026-09-25, PLAN-3319.01)" (`mqtt_db_manager.py`).

## Voice

Comments are dated, with the audit label and the measured number. Log lines use emoji:

- "⚠️  publishing SYNTHETIC telemetry (--demo). These are not readings." (`mqtt_agent.py`)
- "🔍 Searching for an active MQTT broker" (`mqtt_agent.py`)
- "A mirror that writes somewhere nobody reads is worse than no mirror." (`mqtt_db_manager.py`)

## Odd choices and scars

- **A test hit the live broker.** A fallback to loopback put a test run on the bench broker under the real agent's client id (2026-11-01). A named broker is now never swapped.
- **The database is beside the script, except in the image,** because compose splits a volume path on every colon.
- **A second database appeared once** one directory lower; the path was joined twice.
- **`publish_all_managers()` still exists** and publishes only the heartbeat.
- **A Rust crate that only printed its name** was removed.
