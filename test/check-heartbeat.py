#!/usr/bin/env python3
# Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
# MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
"""The heartbeat's shape, and the roster it carries is read off the bus.

    python3 PODS/POD.databus/DATABUS.agent.MQTT/test/check-heartbeat.py

No broker: a recorder stands in for the client and incoming/api messages are
handed to on_message directly (2026-10-30 audit, agent.MQTT #1 and #5).
"""
import importlib.util
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
spec = importlib.util.spec_from_file_location("mqtt_agent", HERE.parent / "mqtt_agent.py")
agent_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent_module)

KEYS = {"agent", "device_id", "status", "broker", "timestamp", "contract_version",
        "active_managers", "managers"}
failures = []


def check(label, condition, detail=""):
    print(f"  {'ok  ' if condition else 'FAIL'}  {label}{'' if condition else ' -- ' + detail}")
    if not condition:
        failures.append(label)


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

online = agent.heartbeat("ONLINE")
check("ONLINE heartbeat carries exactly the documented keys", set(online) == KEYS, repr(sorted(online)))
check("status ONLINE, agent named, broker host:port",
      online["status"] == "ONLINE" and online["agent"] == "APK:BareMetal_MQTT_Exchange"
      and online["broker"] == "127.0.0.1:1883", repr(online))
check("contract_version is the contracts' edition",
      online["contract_version"] == agent_module.exchange_bus.CONTRACT_VERSION
      and isinstance(online["contract_version"], str), repr(online["contract_version"]))
check("timestamp is epoch seconds", isinstance(online["timestamp"], float) and online["timestamp"] > 1.7e9)
check("an empty roster before any plugin is seen", online["active_managers"] == 0 and online["managers"] == {})

api = {"build": {"contract_version": "0.1.0", "plugin_version": "1.2.3"}, "plugin": {"name": "PTP"}}
agent.on_message(None, None, Message("APK.audio/System/Protocols/ptp/incoming/api", json.dumps(api).encode()))
agent.on_message(None, None, Message("APK.audio/System/Protocols/sap/incoming/api", b'{"plugin":{"name":"SAP"}}'))
agent.on_message(None, None, Message("APK.audio/System/Protocols/ptp/incoming/state", b'{}'))
beat = agent.client.sent[-1]
check("a plugin joining republishes the heartbeat, retained, qos 1",
      beat[0] == "APK.audio/System/Heartbeat" and beat[2] is True and beat[3] == 1, repr(beat[:1] + beat[2:]))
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

offline = agent.heartbeat("OFFLINE")
check("OFFLINE (the Last Will) has the same keys and claims no roster",
      set(offline) == KEYS and offline["status"] == "OFFLINE" and offline["managers"] == {})

print()
if failures:
    print(f"FAILED: {len(failures)} check(s)")
    sys.exit(1)
print("PASS: the heartbeat holds its shape and its roster comes from the bus.")
