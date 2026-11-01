#!/usr/bin/env python3
# Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
# MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
"""
💾 Bare Metal MQTT Database Manager & Store (mqtt_db_manager.py)
---------------------------------------------------------------------
Author: Anthony P. Kuzub (i @ Like . audio)

Stores, indexes, and queries all MQTT messages, telemetry history, manager configs,
and liveness heartbeats into a local SQLite database under `Storage:MQTT/`.

Database File: `Storage:MQTT/mqtt_exchange.db`, or $APK_MQTT_DB when set.
"""

import os
import sys
import json
import sqlite3
import time
import argparse
import threading

import exchange_bus
import loopback_telemetry

# The roster id in NODE.BareMetal's agents.json, and the loopback's `agent`.
TELEMETRY_AGENT = "mqtt-store"

# This file already LIVES in the exchange directory. Joining that name on again
# resolved to "MQTT Data base/MQTT Data base/mqtt_exchange.db" — a second,
# empty database one directory below the real one, created silently on first
# run. A mirror that writes somewhere nobody reads is worse than no mirror.
DATABASE_DIRECTORY = os.path.dirname(os.path.abspath(__file__))

# APK_MQTT_DB IS HOW THE DATABASE LEAVES THE SOURCE DIRECTORY, AND IT EXISTS
# BECAUSE OF A COLON. In a checkout the database belongs beside this file and
# the default below puts it there. In the container it cannot: this directory
# is `Storage:MQTT`, and compose re-serialises even the long `type: volume`
# form into `source:target:mode` before handing it to the daemon, which splits
# on every colon — so `docker compose up` fails outright with
#
#     invalid volume specification: '<vol>:/app/BareMetal/Storage:MQTT:rw'
#
# and the whole node never starts. A volume over this directory would also
# shadow the agent sources copied in beside the database, so a rebuilt image
# would keep running the volume's older mqtt_agent.py. Both problems go away by
# persisting the ONE file that is state: the Dockerfile points this variable at
# /var/lib/apkaudio, which is the state volume compose already pins.
DATABASE_FILE = os.environ.get("APK_MQTT_DB") or os.path.join(
    DATABASE_DIRECTORY, "mqtt_exchange.db")

# ONE CONNECTION AND A COMMIT A SECOND, NOT A CONNECTION AND A COMMIT PER MESSAGE.
# This logger subscribes to `#`, so it runs once for every message on the bus.
# It used to open SQLite, insert and commit — an fsync — for each one, which on
# an idle bench was the node's single largest cost (1.2 % of a core, measured
# 2026-09-25, PLAN-3319.01) and grew with traffic. Rows now go into one open
# connection and are committed together at most every COMMIT_EVERY_S, or at once
# when COMMIT_ROWS pile up. What a crash can lose is the last second of a log
# nobody replays; WAL keeps the file consistent either way.
COMMIT_EVERY_S = float(os.environ.get("APK_MQTT_DB_COMMIT_S", "1.0"))

# READ FROM config.ini [database], NOT HARD-CODED (2026-10-30 audit, #3): the
# file said batch_write_size = 100 and log_retention_days = 30 while the code
# committed at 500 rows and pruned nothing, so a `#` logger grew without bound.
_config = exchange_bus.load_config()
COMMIT_ROWS = max(1, _config.getint("database", "batch_write_size", fallback=100))
LOG_RETENTION_DAYS = max(0.0, _config.getfloat("database", "log_retention_days", fallback=30))
PRUNE_EVERY_S = 3600.0


def parse_filters(text):
    """config.ini `ignore_topics`: one MQTT topic filter per line (or comma)."""
    return tuple(f.strip() for f in (text or "").replace(",", "\n").splitlines() if f.strip())


def topic_matches(topic_filter, topic):
    """MQTT filter matching: `+` is one level, a trailing `#` is the rest.
    A `$`-topic is matched only by a filter that names it (MQTT 4.7.2)."""
    f, t = topic_filter.split("/"), topic.split("/")
    if topic.startswith("$") and f[0] in ("+", "#"):
        return False
    for i, level in enumerate(f):
        if level == "#":
            return i == len(f) - 1
        if i >= len(t) or (level != "+" and level != t[i]):
            return False
    return len(f) == len(t)


# THE STANDING RECORD LEAVES SOME TOPICS OUT, BY CONFIG (ROAD-3457). This logger
# subscribes to `#`; a per-line simulator at 60× put ~9,700 msg/s into SQLite.
# Which topics are left out is config.ini [database] ignore_topics, not code.
IGNORE_TOPICS = parse_filters(_config.get("database", "ignore_topics", fallback=""))


class MqttDatabaseManager:
    def __init__(self, database_path=DATABASE_FILE, retention_days=None, commit_rows=None,
                 ignore_topics=None):
        self.database_path = database_path
        self.ignore_topics = IGNORE_TOPICS if ignore_topics is None else tuple(ignore_topics)
        self.ignored = 0
        self.retention_days = LOG_RETENTION_DAYS if retention_days is None else retention_days
        self.commit_rows = COMMIT_ROWS if commit_rows is None else max(1, commit_rows)
        os.makedirs(os.path.dirname(database_path), exist_ok=True)
        self.init_database()
        self._lock = threading.Lock()
        self._writer = None
        self._pending = 0
        self._flusher = None

    def _connection(self):
        """The one long-lived writer connection, opened on first use."""
        if self._writer is None:
            self._writer = sqlite3.connect(self.database_path, check_same_thread=False)
            self._writer.execute("PRAGMA journal_mode=WAL")
            self._writer.execute("PRAGMA synchronous=NORMAL")
        return self._writer

    def flush(self):
        """Commit whatever is pending. Safe to call from any thread."""
        with self._lock:
            if self._writer is not None and self._pending:
                self._writer.commit()
                self._pending = 0

    def start_flusher(self):
        """The background commit, every COMMIT_EVERY_S, for as long as the process lives."""
        if self._flusher is not None:
            return

        def run():
            pruned_at = time.monotonic()
            while True:
                time.sleep(COMMIT_EVERY_S)
                try:
                    self.flush()
                    if time.monotonic() - pruned_at >= PRUNE_EVERY_S:
                        pruned_at = time.monotonic()
                        self.prune()
                except sqlite3.Error as e:
                    print(f"⚠️ [DB Logging Error] commit: {e}")

        self._flusher = threading.Thread(target=run, name="db-flusher", daemon=True)
        self._flusher.start()

    def prune(self, now=None):
        """Delete log and telemetry rows older than retention_days. Returns the
        number of rows deleted; 0 days keeps everything. manager_configs is the
        LATEST document per manager, not history, so it is never pruned."""
        if not self.retention_days:
            return 0
        cutoff = (now or time.time()) - self.retention_days * 86400.0
        with self._lock:
            connection = self._connection()
            deleted = connection.execute(
                "DELETE FROM mqtt_logs WHERE received_at < ?", (cutoff,)).rowcount
            deleted += connection.execute(
                "DELETE FROM telemetry_history WHERE timestamp < ?", (cutoff,)).rowcount
            connection.commit()
            self._pending = 0
        if deleted:
            print(f"🧹 [DB] pruned {deleted} row(s) older than {self.retention_days:g} day(s)")
        return deleted

    def get_connection(self):
        return sqlite3.connect(self.database_path)

    def init_database(self):
        print(f"🗄️ Initializing SQLite database at {self.database_path}...")
        with self.get_connection() as connection:
            cursor = connection.cursor()
            
            # 1. Raw Message Log Table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS mqtt_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    topic TEXT NOT NULL,
                    payload TEXT,
                    qos INTEGER,
                    retain INTEGER,
                    received_at REAL
                )
            """)

            # 2. Manager Configurations Table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS manager_configs (
                    manager_id TEXT PRIMARY KEY,
                    topic TEXT NOT NULL,
                    config_json TEXT NOT NULL,
                    updated_at REAL
                )
            """)

            # 3. Hardware Telemetry History Table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS telemetry_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT NOT NULL,
                    sensor_name TEXT NOT NULL,
                    value REAL,
                    unit TEXT,
                    timestamp REAL
                )
            """)

            # Indexing for high-speed lookup
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_topic ON mqtt_logs (topic);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_telemetry_sensor ON telemetry_history (device_id, sensor_name);")
            connection.commit()
            print("✅ Database schema initialized successfully.")

    def ignores(self, topic):
        """Is `topic` left out of the standing record (config.ini ignore_topics)?"""
        return any(topic_matches(f, topic) for f in self.ignore_topics)

    def log_message(self, topic, payload_str, qos=0, retain=0):
        """Record one message. False when an ignore_topics filter leaves it out."""
        if self.ignores(topic):
            self.ignored += 1
            return False
        with self._lock:
            connection = self._connection()
            cursor = connection.cursor()
            now = time.time()
            cursor.execute(
                "INSERT INTO mqtt_logs (topic, payload, qos, retain, received_at) VALUES (?, ?, ?, ?, ?)",
                (topic, payload_str, qos, retain, now)
            )

            # Try parsing JSON to extract structured telemetry/config
            try:
                data = json.loads(payload_str)
                if topic.endswith("/config") and isinstance(data, dict):
                    manager = data.get("manager") or topic.split("/")[-2]
                    cursor.execute(
                        "INSERT OR REPLACE INTO manager_configs (manager_id, topic, config_json, updated_at) VALUES (?, ?, ?, ?)",
                        (manager, topic, payload_str, now)
                    )
                elif topic.endswith("/telemetry") and isinstance(data, dict):
                    device_id = data.get("device_id", "unknown")
                    for k, v in data.items():
                        if isinstance(v, (int, float)):
                            cursor.execute(
                                "INSERT INTO telemetry_history (device_id, sensor_name, value, unit, timestamp) VALUES (?, ?, ?, ?, ?)",
                                (device_id, k, float(v), "raw", now)
                            )
            except Exception:
                pass
            self._pending += 1
            if self._pending >= self.commit_rows:
                connection.commit()
                self._pending = 0
        return True

    def query_recent_logs(self, limit=20):
        self.flush()
        with self.get_connection() as connection:
            cursor = connection.cursor()
            cursor.execute("SELECT topic, payload, received_at FROM mqtt_logs ORDER BY id DESC LIMIT ?", (limit,))
            return cursor.fetchall()

class MqttDatabaseSubscriber:
    def __init__(self, database, broker="127.0.0.1", port=1883, telemetry=None):
        self.db = database
        # Loopback telemetry: packets_received is a message WRITTEN to
        # mqtt_logs — an ignore_topics match or a row that failed is not one.
        # This agent publishes nothing, so messages_published stays 0.
        self.telemetry = telemetry or loopback_telemetry.Silent(TELEMETRY_AGENT)
        self.broker = broker
        self.port = port
        self.client = exchange_bus.new_client("BareMetal_DB_Logger")
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message

    def on_connect(self, client, userdata, flags, rc):
        if rc == 0:
            print(f"⚡ [DB Logger Agent] Connected to broker {self.broker}:{self.port}")
            self.client.subscribe("#")  # Subscribe to all topics for persistence logging
            print("📡 [DB Logger Agent] Subscribed to '#' (All MQTT Exchange Topics)")
            for f in self.db.ignore_topics:
                print(f"🙈 [DB Logger Agent] not recorded: {f}")
        else:
            print(f"❌ [DB Logger Agent] Connection failed: {rc}")

    def on_message(self, client, userdata, message):
        try:
            payload_str = message.payload.decode('utf-8')
            if self.db.log_message(message.topic, payload_str, message.qos, message.retain):
                self.telemetry.packet_received()
        except Exception as e:
            print(f"⚠️ [DB Logging Error] {e}")

    def run(self):
        print(f"🔐 [DB Logger Agent] connecting {exchange_bus.describe_auth()}")
        self.db.prune()
        self.db.start_flusher()
        try:
            # connect_async + retry_first_connection: a broker that is down
            # at start is retried in place (paho backoff 1 s..2 min) rather
            # than raising out of here and costing a supervisor restart each
            # time. Alive with nothing written reads `running` on the loopback.
            self.client.connect_async(self.broker, self.port, 60)
            self.client.loop_forever(retry_first_connection=True)
        except KeyboardInterrupt:
            print("\n🛑 DB Logger stopped.")
        except Exception as e:
            self.telemetry.fatal(f"broker {self.broker}:{self.port}: {e}")
            raise
        finally:
            self.db.flush()

def main():
    parser = argparse.ArgumentParser(description="Bare Metal MQTT Database Manager")
    parser.add_argument('--init', action='store_true', help="Initialize/Verify database schema")
    parser.add_argument('--listen', action='store_true', help="Listen to MQTT broker and log to DB")
    parser.add_argument('--query', action='store_true', help="Query recent logs from DB")
    parser.add_argument('--broker', default=None, help="MQTT Broker host (default: config.ini [mqtt])")
    parser.add_argument('--port', type=int, default=None, help="MQTT Broker port")
    parser.add_argument('--telemetry-port', type=int, default=None,
                        help="With --listen: serve GET /status + /telemetry on 127.0.0.1:PORT "
                             "(default: $APK_TELEMETRY_PORT, which the supervisor sets from "
                             "agents.json; neither = not served)")
    args = parser.parse_args()

    database = MqttDatabaseManager()

    if args.query:
        print("📊 Recent Database Logs:")
        for topic, payload, t in database.query_recent_logs():
            print(f"[{time.strftime('%H:%M:%S', time.localtime(t))}] {topic} ➔ {payload[:80]}")
    elif args.listen:
        host, port, _ = exchange_bus.broker_candidates(host=args.broker, port=args.port)[0]
        telemetry = loopback_telemetry.start(
            TELEMETRY_AGENT, "MQTT bus to SQLite — the standing record",
            exchange_bus.load_config(), port_flag=args.telemetry_port)
        sub = MqttDatabaseSubscriber(database, broker=host, port=port, telemetry=telemetry)
        sub.run()
    else:
        print(f"✅ SQLite Database ready at: {database.database_path}")

if __name__ == '__main__':
    main()
