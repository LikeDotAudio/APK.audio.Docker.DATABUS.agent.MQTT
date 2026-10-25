#!/usr/bin/env python3
# Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
# MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
"""The exchange agent writes no `System/Protocols/{token}/config`.

Measured 2026-10-25: on every node boot it replaced the runner's retained config
for dante, nmos, ptp, sap, midi, avb, visa, aes70, osc (and the orchestrator's
for mqtt) with its own `{"manager": …, "source": "APK:BareMetal"}` document.

    python3 PODS/POD.databus/DATABUS.agent.MQTT/test/check-manager-config-topics.py
"""
import importlib.util
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("mqtt_agent", HERE.parent / "mqtt_agent.py")
agent_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent_module)


class Recorder:
    def __init__(self):
        self.sent = []

    def publish(self, topic, payload, retain=False, qos=0):
        self.sent.append((topic, payload, retain))


def main():
    agent = agent_module.ComprehensiveMqttExchangeAgent(broker="127.0.0.1", port=1883)
    agent.client = Recorder()
    agent.connected_broker, agent.connected_port = "127.0.0.1", 1883
    agent.publish_all_managers()
    configs = [t for t, _, _ in agent.client.sent if t.endswith("/config")]
    bad = [t for t in configs if t.startswith("APK.audio/System/Protocols/")]
    assert not bad, f"wrote into protocol namespaces: {bad}"
    print("  ok    no System/Protocols/{token}/config written")
    own = [t for t in configs if t.startswith("APK.audio/System/BareMetal/")]
    assert own, "its own BareMetal/* manager documents are still published"
    for t, payload, retain in agent.client.sent:
        if t in own:
            assert json.loads(payload)["source"] == "APK:BareMetal" and retain
    print(f"  ok    its own {len(own)} BareMetal/* documents are still published, retained")
    print("\nexchange agent: speaks only in its own namespace")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as e:
        print(f"  FAIL  {e}")
        sys.exit(1)
