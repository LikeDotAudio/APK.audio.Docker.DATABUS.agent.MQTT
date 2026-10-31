#!/usr/bin/env python3
# Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
# MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
"""The exchange agent writes no `System/Protocols/{token}/config` — and, since
the 2026-10-30 audit, no `<manager>/config` at all: it owns no manager.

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
sys.path.insert(0, str(HERE.parent))   # mqtt_agent imports exchange_bus beside it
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
    # 2026-10-30 audit #1: it owns no manager, so it writes no /config anywhere.
    assert not configs, f"wrote manager configs it does not own: {configs}"
    print("  ok    no <manager>/config written anywhere (it runs none of them)")
    assert not hasattr(agent_module, "MANAGERS"), "the hard-coded MANAGERS table is back"
    print("  ok    no hard-coded MANAGERS table")
    topics = [t for t, _, _ in agent.client.sent]
    assert topics == ["APK.audio/System/Agents/BareMetal_MQTT_Exchange"], \
        f"published more than its heartbeat: {topics}"
    print("  ok    the heartbeat is the only thing it publishes on connect")
    print("\nexchange agent: speaks only for itself")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as e:
        print(f"  FAIL  {e}")
        sys.exit(1)
