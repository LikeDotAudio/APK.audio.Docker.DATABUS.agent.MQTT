#!/usr/bin/env python3
# Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
# MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
"""mqtt-exchange and mqtt-store answer GET /telemetry on the loopback, and the
counters count what they say (ROAD-3452).

    python3 PODS/POD.databus/DATABUS.agent.MQTT/test/check-loopback-telemetry.py

No broker and no runtime database: messages are handed to on_message, the
store writes to a temporary SQLite file, and the HTTP surface binds a port the
kernel picked as free. The state word is checked against contracts'
`observed_state`, the rule the supervisor applies.
"""
import importlib.util
import json
import os
import pathlib
import socket
import sys
import tempfile
import types
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE.parent / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


loopback_telemetry = load("loopback_telemetry")
agent_module = load("mqtt_agent")
store_module = load("mqtt_db_manager")
import exchange_bus                                     # noqa: E402

failures = []


def check(label, condition, detail=""):
    print(f"  {'ok  ' if condition else 'FAIL'}  {label}{'' if condition else ' -- ' + str(detail)}")
    if not condition:
        failures.append(label)


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def get(port, path):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=2) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


class Info:
    def __init__(self, rc):
        self.rc = rc


class Recorder:
    """Stands in for the paho client; `rc` is what each publish returns."""
    def __init__(self, rc=0):
        self.rc, self.sent = rc, []

    def publish(self, topic, payload, retain=False, qos=0):
        self.sent.append(topic)
        return Info(self.rc)


exchange_bus.contracts()
try:
    from apkaudio_contracts import baremetal_telemetry as rule
except ImportError:
    print("  skip  apkaudio_contracts not importable here — nothing to serve")
    sys.exit(0)

print("port choice")
check("--telemetry-port beats the environment", loopback_telemetry.chosen_port(8300, "8236") == 8300)
check("APK_TELEMETRY_PORT when no flag", loopback_telemetry.chosen_port(None, "8236") == 8236)
check("neither, garbage or 0 is off",
      loopback_telemetry.chosen_port(None, None) is None
      and loopback_telemetry.chosen_port(None, "x") is None
      and loopback_telemetry.chosen_port(None, "0") is None)

print("unread config keys")
check("config.ini as committed: every key is read",
      loopback_telemetry.unread_config_keys(exchange_bus.load_config()) == 0)
import configparser                                     # noqa: E402
extra = configparser.ConfigParser()
extra.read_string("[mqtt]\nhost = x\nws_port = 9001\n[topics]\nroot = y\n")
check("an inert key and a dead section are counted", loopback_telemetry.unread_config_keys(extra) == 2)

print("mqtt-exchange")
port = free_port()
telemetry = loopback_telemetry.start("mqtt-exchange", "exchange", exchange_bus.load_config(),
                                     port_flag=port, env={})
check("serves on the given port", telemetry.port == port)
agent = agent_module.ComprehensiveMqttExchangeAgent(broker="127.0.0.1", port=1, telemetry=telemetry)
agent.client = Recorder()
status, doc = get(port, "/telemetry")
check("answers 200 before any traffic", status == 200, status)
check("alive, nothing taken: running", rule.observed_state(doc) == "running" and doc["state"] == "running", doc)
check("key for key the runner's document",
      set(doc) == {"schemaVersion", "agent", "kind", "status", "title", "version", "state",
                   "reason", "uptime_s", "counters"}, sorted(doc))
check("counters block", set(doc["counters"]) == {"packets_received", "messages_published",
                                                  "publish_failures", "unread_config_keys"},
      doc["counters"])
api = f"{exchange_bus.PROTOCOLS}/ptp/{exchange_bus.INCOMING}/{exchange_bus.LEAF_API}"
agent.on_message(None, None, types.SimpleNamespace(topic=api, payload=b'{"name": "ptp"}'))
agent.on_message(None, None, types.SimpleNamespace(topic="APK.audio/elsewhere", payload=b"x"))
status, doc = get(port, "/telemetry")
check("one incoming/api taken is one packet; a stray topic is not",
      doc["counters"]["packets_received"] == 1, doc["counters"])
check("roster change republished the heartbeat: one accepted publish",
      doc["counters"]["messages_published"] == 1 and doc["counters"]["publish_failures"] == 0, doc["counters"])
check("a packet taken reads serving", rule.observed_state(doc) == "serving", doc)
agent.client = Recorder(rc=4)                           # MQTT_ERR_NO_CONN
agent.publish_heartbeat()
_, doc = get(port, "/telemetry")
check("a refused publish is a publish_failure", doc["counters"]["publish_failures"] == 1, doc["counters"])
status, doc = get(port, "/status")
check("/status says the word and who", status == 200 and doc["agent"] == "mqtt-exchange"
      and doc["state"] == "serving", doc)
check("unknown route is 404", get(port, "/nope")[0] == 404)
telemetry.fatal("broker 127.0.0.1:1: refused")
_, doc = get(port, "/telemetry")
check("a fatal reads failed with its reason", rule.observed_state(doc) == "failed"
      and doc["reason"].startswith("broker"), doc)

print("mqtt-store")
port = free_port()
telemetry = loopback_telemetry.start("mqtt-store", "store", exchange_bus.load_config(),
                                     port_flag=None, env={"APK_TELEMETRY_PORT": str(port)})
check("serves on APK_TELEMETRY_PORT", telemetry.port == port)
with tempfile.TemporaryDirectory() as folder:
    database = store_module.MqttDatabaseManager(os.path.join(folder, "t.db"),
                                                ignore_topics=["APK.audio/noisy/#"])
    subscriber = store_module.MqttDatabaseSubscriber.__new__(store_module.MqttDatabaseSubscriber)
    subscriber.db, subscriber.telemetry = database, telemetry
    _, doc = get(port, "/telemetry")
    check("nothing written: running", rule.observed_state(doc) == "running", doc)
    for topic in ("APK.audio/a", "APK.audio/noisy/x", "APK.audio/b"):
        subscriber.on_message(None, None, types.SimpleNamespace(topic=topic, payload=b"1", qos=0, retain=0))
    subscriber.on_message(None, None, types.SimpleNamespace(topic="APK.audio/c", payload=b"\xff", qos=0, retain=0))
    _, doc = get(port, "/telemetry")
    check("two rows written = two packets (ignored and undecodable are not)",
          doc["counters"]["packets_received"] == 2, doc["counters"])
    check("the store publishes nothing", doc["counters"]["messages_published"] == 0, doc["counters"])
    check("serving", rule.observed_state(doc) == "serving", doc)
    database.flush()

print("no port")
silent = loopback_telemetry.start("mqtt-store", "store", exchange_bus.load_config(), env={})
check("no flag and no env binds nothing", silent.port is None)

print(f"— {len(failures)} failed")
sys.exit(1 if failures else 0)
