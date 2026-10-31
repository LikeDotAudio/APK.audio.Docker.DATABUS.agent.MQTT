#!/usr/bin/env python3
# Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
# MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
"""
🧹 Clear the retained `/status` messages this agent should never have published.

`mqtt_agent.py` published `{"state": "ONLINE", "health": "GOOD"}` **retained**
for every entry in `MANAGERS` -- fourteen topics -- while running none of them.
It no longer does. That fixes tomorrow and does nothing about today, because a
retained message is held by the BROKER, not by the publisher: stopping the
publisher leaves every one of them sitting there, and a shell joining fresh is
still told fourteen managers are online.

Clearing a retained topic means publishing a **zero-length payload** to it with
the retain flag set. There is no other way, and it is the step that is easy to
forget -- which is why it is a file rather than a sentence in a plan.

    python3 clear-retained-status.py --list         # what is retained, right now
    python3 clear-retained-status.py                # dry run: what would be cleared
    python3 clear-retained-status.py --clear        # actually clear them

Only the `/status` and `/config` of the fourteen topics the old agent's
manager table named (LEGACY_MANAGER_TOPICS below) are touched, and only when
the retained payload has the old agent's own shape (`ours()`), so a runner's
config on the same topic is never cleared. `--clear` has to be typed.

See PLAN-06.03.
"""

import argparse
import json
import sys
import time

try:
    import paho.mqtt.client  # noqa: F401
except ImportError:
    sys.exit("❌ paho-mqtt is required:  pip install paho-mqtt")

import exchange_bus

# WHAT OLDER VERSIONS OF mqtt_agent.py LEFT RETAINED, AS HISTORY — NOT A ROSTER.
# The agent no longer carries a manager table (2026-10-30 audit, #1) and this
# file no longer imports it (#8). These are the fourteen topics its old table
# named; each one's `/status` was a false retained ONLINE, and each one's
# `/config` a document it had no business writing. They are frozen here
# because they are the agent's own past writes, which no bus read can tell
# apart from a live owner's on the /status side.
_S = exchange_bus.SYSTEM
LEGACY_MANAGER_TOPICS = (
    f"{_S}/BareMetal/ESP32_Beskar2d2", f"{_S}/BareMetal/HAL_Fader",
    f"{_S}/Protocols/aes70", f"{_S}/Protocols/osc", f"{_S}/Protocols/midi",
    f"{_S}/Protocols/visa", f"{_S}/Protocols/ptp", f"{_S}/Protocols/avb",
    f"{_S}/Protocols/sap", f"{_S}/Protocols/dante", f"{_S}/Protocols/nmos",
    f"{_S}/Protocols/mqtt", f"{_S}/BareMetal/MonitorProbes/LinuxDesktop",
    f"{_S}/BareMetal/HID/SpaceNavigator",
)


def _client(client_id):
    """exchange_bus.new_client: either paho, the bench credentials applied."""
    return exchange_bus.new_client(client_id)


def targets():
    """Every topic this agent may once have written retained — plus its old
    heartbeat at the undeclared System/Heartbeat (it beats at System/Agents/
    BareMetal_MQTT_Exchange since the SDK/contracts audit, BM-06)."""
    return sorted([f"{t}/status" for t in LEGACY_MANAGER_TOPICS]
                  + [f"{t}/config" for t in LEGACY_MANAGER_TOPICS]
                  + [exchange_bus.LEGACY_HEARTBEAT])


def ours(topic, payload):
    """Is this retained message one the old agent wrote? Every legacy /status
    is (nothing else publishes those shapes there any more — the runners write
    their own and retain them under their own Last Will, which this never
    touches: see the /status check). A /config is ours ONLY when it carries the
    agent's own `"source": "APK:BareMetal"` + `"manager"` shape — a runner's
    config on the same topic is left alone."""
    try:
        doc = json.loads(payload)
    except (ValueError, TypeError):
        return False
    if not isinstance(doc, dict):
        return False
    if topic == exchange_bus.LEGACY_HEARTBEAT:
        return doc.get("agent") == "APK:BareMetal_MQTT_Exchange"
    if topic.endswith("/config"):
        return doc.get("source") == "APK:BareMetal" and "manager" in doc
    return doc.get("state") == "ONLINE" and doc.get("health") == "GOOD"


def collect(host, port, seconds=3.0):
    """Subscribe to each target and note which ones the broker replays.

    A retained message arrives immediately on subscribe, so anything that turns
    up inside the window is retained by definition -- there is no live publisher
    for these topics any more.
    """
    seen = {}
    client = _client("apk_retained_status_sweep")
    client.on_message = lambda c, u, m: seen.setdefault(m.topic, m.payload)
    client.connect(host, port, 30)
    client.loop_start()
    for topic in targets():
        client.subscribe(topic)
    time.sleep(seconds)
    client.loop_stop()
    client.disconnect()
    return seen


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    first = exchange_bus.broker_candidates()[0]
    parser.add_argument("--host", default=first[0])
    parser.add_argument("--port", type=int, default=first[1])
    parser.add_argument("--list", action="store_true", help="show what is retained and stop")
    parser.add_argument("--clear", action="store_true",
                        help="publish an empty retained payload to each, removing it")
    args = parser.parse_args()

    print(f"🔎 {args.host}:{args.port} - checking {len(targets())} retained topics")
    retained = {t: p for t, p in collect(args.host, args.port).items() if ours(t, p)}

    if not retained:
        print("✅ nothing retained on any of them. Nothing to clear.")
        return 0

    for topic in sorted(retained):
        print(f"    retained  {topic}  {retained[topic][:60]!r}")

    if args.list or not args.clear:
        print(f"\n{len(retained)} retained status message(s). "
              f"Re-run with --clear to remove them.")
        return 0

    client = _client("apk_retained_status_clear")
    client.connect(args.host, args.port, 30)
    client.loop_start()
    for topic in sorted(retained):
        client.publish(topic, payload=b"", qos=1, retain=True).wait_for_publish()
        print(f"    cleared   {topic}")
    time.sleep(1.0)
    client.loop_stop()
    client.disconnect()

    left = {t: p for t, p in collect(args.host, args.port).items() if ours(t, p)}
    if left:
        print(f"\n❌ {len(left)} still retained: {sorted(left)}")
        return 1
    print(f"\n✅ {len(retained)} cleared, and a re-subscribe now replays none of them.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
