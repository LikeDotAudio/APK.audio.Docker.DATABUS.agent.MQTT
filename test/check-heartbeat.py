#!/usr/bin/env python3
# Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
# MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
"""The heartbeat is an AgentHeartbeat at System/Agents/<agent>, and the roster
it carries is read off the bus.

    python3 PODS/POD.databus/DATABUS.agent.MQTT/test/check-heartbeat.py

No broker: a recorder stands in for the client and incoming/api messages are
handed to on_message directly (2026-10-30 audit #1 #5; SDK/contracts audit
BM-04, BM-06). The schema rules below are contracts/src/heartbeat.ts
AgentHeartbeatSchema, and they are first proven against the contracts' own
vectors (contracts/vectors/payloads/AgentHeartbeat/{valid,invalid}) when the
checkout has them, so this file cannot drift into a private reading.
"""
import importlib.util
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
spec = importlib.util.spec_from_file_location("mqtt_agent", HERE.parent / "mqtt_agent.py")
agent_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent_module)

STATUSES = {"starting", "online", "degraded", "stub", "stopping", "offline"}
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$")
failures = []


def check(label, condition, detail=""):
    print(f"  {'ok  ' if condition else 'FAIL'}  {label}{'' if condition else ' -- ' + detail}")
    if not condition:
        failures.append(label)


def heartbeat_problems(doc):
    """AgentHeartbeatSchema, as rules (tolerant of unknown fields)."""
    out = []
    if not isinstance(doc, dict):
        return ["not an object"]
    if doc.get("schemaVersion") != 1:
        out.append("schemaVersion != 1")
    if not isinstance(doc.get("agent"), str) or not re.fullmatch(r"[A-Za-z0-9_-]+", doc["agent"]):
        out.append("agent")
    if doc.get("status") not in STATUSES:
        out.append("status")
    for key in ("startedAt", "lastBeat"):
        if not isinstance(doc.get(key), str) or not ISO.match(doc[key]):
            out.append(key)
    for key in ("version", "partition", "host"):
        if key in doc and not isinstance(doc[key], str):
            out.append(key)
    if "pid" in doc and (not isinstance(doc["pid"], int) or isinstance(doc["pid"], bool)):
        out.append("pid")
    return out


# --- the rules agree with the contracts' vectors -----------------------------
vectors = None
for parent in HERE.parents:
    candidate = parent / "contracts" / "vectors" / "payloads" / "AgentHeartbeat"
    if candidate.is_dir():
        vectors = candidate
        break
if vectors:
    for path in sorted((vectors / "valid").glob("*.json")):
        check(f"vector valid/{path.name} passes the rules", not heartbeat_problems(json.loads(path.read_text())))
    for path in sorted((vectors / "invalid").glob("*.json")):
        check(f"vector invalid/{path.name} fails the rules", bool(heartbeat_problems(json.loads(path.read_text()))))
else:
    print("  skip  contracts vectors not in this checkout")


class Recorder:
    def __init__(self):
        self.sent = []

    def publish(self, topic, payload, retain=False, qos=0):
        self.sent.append((topic, json.loads(payload), retain, qos))


class Message:
    def __init__(self, topic, payload):
        self.topic, self.payload = topic, payload


agent = agent_module.ComprehensiveMqttExchangeAgent(broker="127.0.0.1", port=1883, device_id="bench-1")
agent.client = Recorder()
agent.connected_broker, agent.connected_port = "127.0.0.1", 1883

check("the topic is the contracts' agents family",
      agent.heartbeat_topic() == "APK.audio/System/Agents/BareMetal_MQTT_Exchange", agent.heartbeat_topic())
check("one beat every BEAT_INTERVAL_MS (10 s)", agent_module.BEAT_INTERVAL_S == 10.0)
online = agent.heartbeat("online")
check("online beat is an AgentHeartbeat", not heartbeat_problems(online), repr(heartbeat_problems(online)))
check("status online, agent BareMetal_MQTT_Exchange, broker host:port",
      online["status"] == "online" and online["agent"] == "BareMetal_MQTT_Exchange"
      and online["broker"] == "127.0.0.1:1883", repr(online))
check("contract_version is the contracts' edition",
      online["contract_version"] == agent_module.exchange_bus.CONTRACT_VERSION
      and isinstance(online["contract_version"], str), repr(online["contract_version"]))
check("an empty roster before any plugin is seen", online["active_managers"] == 0 and online["managers"] == {})

api = {"build": {"contract_version": "0.1.0", "plugin_version": "1.2.3"}, "plugin": {"name": "PTP"}}
agent.on_message(None, None, Message("APK.audio/System/Protocols/ptp/incoming/api", json.dumps(api).encode()))
agent.on_message(None, None, Message("APK.audio/System/Protocols/sap/incoming/api", b'{"plugin":{"name":"SAP"}}'))
agent.on_message(None, None, Message("APK.audio/System/Protocols/ptp/incoming/state", b'{}'))
beat = agent.client.sent[-1]
check("a plugin joining republishes the heartbeat, retained, qos 1",
      beat[0] == agent.heartbeat_topic() and beat[2] is True and beat[3] == 1, repr(beat[:1] + beat[2:]))
check("the roster is what described itself at incoming/api",
      beat[1]["managers"] == {"ptp": {"name": "PTP", "version": "1.2.3", "contract_version": "0.1.0"},
                              "sap": {"name": "SAP"}} and beat[1]["active_managers"] == 2,
      repr(beat[1]["managers"]))

sent = len(agent.client.sent)
agent.on_message(None, None, Message("APK.audio/System/Protocols/ptp/incoming/api", json.dumps(api).encode()))
check("a plugin refreshing its document does not republish", len(agent.client.sent) == sent)
agent.on_message(None, None, Message("APK.audio/System/Protocols/sap/incoming/api", b""))
check("an empty retained payload retracts the plugin",
      agent.client.sent[-1][1]["managers"].keys() == {"ptp"})

will = agent.heartbeat("offline", will=True)
check("the Last Will is an offline AgentHeartbeat claiming no roster",
      not heartbeat_problems(will) and will["status"] == "offline" and will["managers"] == {})
check("the will's lastBeat is the connect time (contract H2)",
      will["lastBeat"] == will["startedAt"] == agent_module.iso(agent.connected_at))

print()
if failures:
    print(f"FAILED: {len(failures)} check(s)")
    sys.exit(1)
print("PASS: the heartbeat is an AgentHeartbeat and its roster comes from the bus.")
