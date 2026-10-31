#!/usr/bin/env python3
# Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
# MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
"""The MQTT store's schema round trips.

WHAT THIS OWNS

Everything in `Storage:MQTT/` that can be proven without a broker: the two
modules import, `MqttDatabaseManager` builds its schema in a scratch database,
and a logged message lands in the right table. `rig` already proves a broker is
listening; nothing proved the store that hangs off it, so a schema edit could
break ingest and no lane would say so.

WHAT IT MUST NOT DO

Connect to a broker, or touch `mqtt_exchange.db`. That file is the runtime
store, deliberately untracked, and a check that writes to it is a check that
corrupts the thing it is checking. Every assertion here runs against a
temporary database that is deleted on the way out.

WHY EVERY READ FLUSHES FIRST

The store batches: rows go into one open writer connection and are committed
every APK_MQTT_DB_COMMIT_S (PLAN-3319.01). A second connection sees only what
is committed, so a read here that did not `flush()` first read back empty and
reported a promotion that had in fact happened (LOOSE-test-check-store-roundtrip).
`query_recent_logs()` flushes on its own; the raw reads below call it explicitly.
"""
from __future__ import annotations

import importlib.util
import os
import sqlite3
import sys
import tempfile

MODULE_DIRECTORY = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

failures: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok    {label}")
    else:
        print(f"  FAIL  {label}{(' -- ' + detail) if detail else ''}")
        failures.append(label)


def load(name: str):
    """Import a module out of a directory whose name has a space in it."""
    path = os.path.join(MODULE_DIRECTORY, f"{name}.py")
    specification = importlib.util.spec_from_file_location(name, path)
    if specification is None or specification.loader is None:
        raise ImportError(f"no loader for {path}")
    module = importlib.util.module_from_spec(specification)
    sys.modules[name] = module
    specification.loader.exec_module(module)
    return module


print("MQTT store: schema round trip, no broker")

# --- the modules import at all ------------------------------------------------
sys.path.insert(0, MODULE_DIRECTORY)
try:
    database_module = load("mqtt_db_manager")
    check("mqtt_db_manager imports", True)
except Exception as error:  # noqa: BLE001 - the failure IS the finding
    check("mqtt_db_manager imports", False, f"{type(error).__name__}: {error}")
    print("\nFAILED: the store cannot be imported; nothing below could run.")
    sys.exit(1)

try:
    load("mqtt_agent")
    check("mqtt_agent imports", True)
except Exception as error:  # noqa: BLE001
    check("mqtt_agent imports", False, f"{type(error).__name__}: {error}")

# --- the doubled-directory defect stays fixed ---------------------------------
# It resolved to "MQTT Data base/MQTT Data base/mqtt_exchange.db" and created a
# second, empty database one level down, silently, on first run.
check(
    "the default store path is not doubled",
    "MQTT Data base" + os.sep + "MQTT Data base" not in database_module.DATABASE_FILE,
    database_module.DATABASE_FILE,
)

# --- the schema round trips in a scratch database -----------------------------
with tempfile.TemporaryDirectory() as scratch:
    scratch_database = os.path.join(scratch, "roundtrip.db")
    store = database_module.MqttDatabaseManager(database_path=scratch_database)

    check("the runtime store was not touched",
          os.path.abspath(store.database_path) != os.path.abspath(database_module.DATABASE_FILE))

    with sqlite3.connect(scratch_database) as connection:
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        indexes = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'")}

    for table in ("mqtt_logs", "manager_configs", "telemetry_history"):
        check(f"table {table} exists", table in tables, f"found {sorted(tables)}")
    for index in ("idx_topic", "idx_telemetry_sensor"):
        check(f"index {index} exists", index in indexes, f"found {sorted(indexes)}")

    # A raw message lands in the log.
    store.log_message("System/BareMetal/Probe/state", '{"status":"ONLINE"}', qos=1, retain=1)
    recent = store.query_recent_logs(limit=5)
    check("a logged message comes back out", len(recent) == 1 and recent[0][0] == "System/BareMetal/Probe/state",
          repr(recent))

    # A /config payload is promoted into manager_configs.
    store.log_message("System/BareMetal/AVB/config", '{"manager":"AVB","info":{"port":1}}')
    store.flush()
    with sqlite3.connect(scratch_database) as connection:
        configs = connection.execute(
            "SELECT manager_id, topic FROM manager_configs").fetchall()
    check("a /config payload is promoted to manager_configs",
          configs == [("AVB", "System/BareMetal/AVB/config")], repr(configs))

    # A /telemetry payload yields one row per NUMERIC field, and no others.
    store.log_message("System/BareMetal/PTP/telemetry",
                      '{"device_id":"bench-1","offset_ns":42,"drift":1.5,"label":"not a number"}')
    store.flush()
    with sqlite3.connect(scratch_database) as connection:
        sensors = sorted(row[0] for row in connection.execute(
            "SELECT sensor_name FROM telemetry_history WHERE device_id='bench-1'"))
    check("only numeric telemetry fields become rows",
          sensors == ["drift", "offset_ns"], repr(sensors))

    # Malformed JSON is logged raw and does not raise.
    before = len(store.query_recent_logs(limit=99))
    store.log_message("System/BareMetal/Junk/state", "this is not json")
    check("a non-JSON payload is logged and does not raise",
          len(store.query_recent_logs(limit=99)) == before + 1)

# --- config.ini [database] is read, and retention prunes (2026-10-30 audit #3) --
check("batch_write_size comes from config.ini",
      database_module.COMMIT_ROWS == database_module._config.getint("database", "batch_write_size"),
      repr(database_module.COMMIT_ROWS))
check("log_retention_days comes from config.ini",
      database_module.LOG_RETENTION_DAYS == database_module._config.getfloat("database", "log_retention_days"),
      repr(database_module.LOG_RETENTION_DAYS))
with tempfile.TemporaryDirectory() as scratch:
    store = database_module.MqttDatabaseManager(database_path=os.path.join(scratch, "prune.db"),
                                                retention_days=30, commit_rows=2)
    store.log_message("System/old/state", "1")
    store.log_message("System/old/telemetry", '{"device_id":"d","v":1}')
    check("commit_rows commits on its own at the configured size", store._pending == 0, repr(store._pending))
    store.flush()
    with sqlite3.connect(store.database_path) as connection:
        connection.execute("UPDATE mqtt_logs SET received_at = received_at - 31*86400")
        connection.execute("UPDATE telemetry_history SET timestamp = timestamp - 31*86400")
    store.log_message("System/new/state", "2")
    deleted = store.prune()
    remaining = [row[0] for row in store.query_recent_logs(limit=9)]
    check("prune deletes rows older than retention, keeps the new one",
          deleted == 3 and remaining == ["System/new/state"], f"deleted={deleted} remaining={remaining}")
    keep = database_module.MqttDatabaseManager(database_path=os.path.join(scratch, "keep.db"),
                                               retention_days=0)
    keep.log_message("System/x", "1")
    check("retention 0 keeps everything", keep.prune() == 0)

# --- ignore_topics leaves topics out of the record, by config (ROAD-3457) ------
match = database_module.topic_matches
check("+ matches one level", match("a/+/c", "a/b/c") and not match("a/+/c", "a/b/x/c"))
check("# matches deeper levels", match("a/#", "a/b/c") and not match("a/#", "b/a"))
check("an exact filter is exact", match("a/b", "a/b") and not match("a/b", "a/b/c") and not match("a/b/c", "a/b"))
check("$SYS is not matched by a leading wildcard", not match("#", "$SYS/x") and not match("+/x", "$SYS/x"))
configured = database_module.IGNORE_TOPICS
root = "APK.audio/System/Protocols/trunk_sim/+/Frame/+/"
check("config.ini seeds the trunk_sim line/ack/voice1/voice5 filters",
      all(root + leaf in configured for leaf in ("line", "ack", "voice1", "voice5")), repr(configured))
proto_root = "APK.audio/System/Protocols/trunk_sim/+/Frames/"
check("config.ini seeds the per-protocol line/ack filters (contracts 0.7.0)",
      all(proto_root + leaf in configured for leaf in ("line", "ack")), repr(configured))
with tempfile.TemporaryDirectory() as scratch:
    store = database_module.MqttDatabaseManager(database_path=os.path.join(scratch, "ignore.db"))
    sim = "APK.audio/System/Protocols/trunk_sim/dante/Frame/dante-01/"
    for leaf in ("line", "ack", "voice1", "voice5"):
        check(f"a filtered topic …/{leaf} is not written", store.log_message(sim + leaf, "HQ,dante-01,U00,a,CLOSE,b,U01,dante-01,HQ") is False)
    proto = "APK.audio/System/Protocols/trunk_sim/dante/Frames/"
    for leaf in ("line", "ack"):
        check(f"a filtered protocol topic …/Frames/{leaf} is not written", store.log_message(proto + leaf, '{"acks":{"dante-01":["x"]}}') is False)
    check("the protocol state document is written", store.log_message(proto + "state", '{"protocol":"dante","frames":{}}') is True)
    check("a normal topic is written", store.log_message(sim + "state", '{"applied":1}') is True)
    check("a reject is still written", store.log_message(sim + "reject", "no such port|x") is True)
    rows = sorted(row[0] for row in store.query_recent_logs(limit=99))
    check("only the unfiltered rows are in mqtt_logs",
          rows == sorted([sim + "reject", sim + "state", proto + "state"]), repr(rows))
    check("the ignored count says how many were left out", store.ignored == 6, repr(store.ignored))
    everything = database_module.MqttDatabaseManager(database_path=os.path.join(scratch, "all.db"), ignore_topics=())
    check("an empty ignore list records everything", everything.log_message(sim + "line", "x") is True)

# --- broker credentials are read the house way (2026-10-30 audit #2) ---------
exchange_bus = sys.modules.get("exchange_bus") or load("exchange_bus")
check("both APK_MQTT_* set is a credential",
      exchange_bus.credentials({"APK_MQTT_USERNAME": "u", "APK_MQTT_PASSWORD": "p"}) == ("u", "p"))
check("half set is anonymous", exchange_bus.credentials({"APK_MQTT_USERNAME": "u"}) is None)

print()
if failures:
    print(f"FAILED: {len(failures)} check(s) -- " + "; ".join(failures))
    sys.exit(1)
print("PASS: the store round trips.")
