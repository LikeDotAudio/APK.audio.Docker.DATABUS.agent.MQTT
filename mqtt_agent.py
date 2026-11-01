#!/usr/bin/env python3
# Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
# MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
"""
📡 Bare Metal Comprehensive MQTT Hardware & Manager Exchange Agent (mqtt_agent.py)
--------------------------------------------------------------------------------------
Author: Anthony P. Kuzub (i @ Like . audio)

The node's MQTT presence: one retained heartbeat (with a Last Will) that
carries the roster of plugins this agent has SEEN describe themselves at
System/Protocols/<token>/incoming/api. It publishes nothing on any manager's
behalf — no table of managers, no /config, no /status (2026-10-30 audit).

Broker Discovery:
- Configured Broker (config.ini `[mqtt] host`), then 127.0.0.1:1883.
- No public fallback. This agent used to try test.mosquitto.org, broker.hivemq.com
  and broker.emqx.io FIRST and reached the internet on every start while a
  mosquitto was listening on loopback; failing over to a public unauthenticated
  broker turns a local outage into a disclosure. See PLAN-06.01.
"""

import os
import json
import time
import socket
import argparse
import threading

import exchange_bus
import loopback_telemetry
from exchange_bus import HEARTBEAT_TOPIC, API_FILTER, PROTOCOLS, AGENT_ID, BEAT_INTERVAL_S

# 🔒 Order matters, and it was backwards. find_working_broker() takes the first
# entry that answers; the configured broker goes first, then the loopback, and
# the public ones are gone rather than demoted (PLAN-06.01). The list itself
# is exchange_bus.broker_candidates(), shared with the store and the clearer.
MQTT_BROKERS = exchange_bus.broker_candidates()

# NO MANAGER TABLE (2026-10-30 audit, agent.MQTT #1). This file used to carry a
# 14-entry MANAGERS dict — topic, description, sensors, actuators for every
# manager on the node — and config.ini `[hardware_managers]` listed them again.
# It ran none of them, and every plugin already describes itself, retained, at
# System/Protocols/<token>/incoming/api. So the roster is READ off the bus
# (API_FILTER) and reported in the heartbeat; nothing is published on any
# manager's behalf. Since the agent owns no manager, it writes no `<manager>/config`.
# The retained /config and /status documents older versions left behind are
# cleared by clear-retained-status.py.

# --demo only: where the SYNTHETIC telemetry goes (the two topics the old
# manager table named for the ESP32 and the fader).
DEMO_ROOT = f"{exchange_bus.SYSTEM}/BareMetal"

# The roster id in NODE.BareMetal's agents.json, and the loopback's `agent`.
TELEMETRY_AGENT = "mqtt-exchange"

# The namespace whose `{token}/config` belongs to the process running the token.
PROTOCOLS_ROOT = PROTOCOLS + "/"


def owns_config_topic(topic):
    """May this agent write `<topic>/config`? Not under System/Protocols/ — and
    since it owns no manager at all, it writes none anywhere else either."""
    return not (topic + "/").startswith(PROTOCOLS_ROOT)


def token_of(topic):
    """`APK.audio/System/Protocols/<token>/incoming/api` -> `<token>`, else None."""
    if not topic.startswith(PROTOCOLS_ROOT):
        return None
    parts = topic[len(PROTOCOLS_ROOT):].split("/")
    return parts[0] if len(parts) == 3 and parts[0] else None


def iso(epoch):
    """ISO-8601 UTC with milliseconds, the AgentHeartbeat datetime form."""
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + f".{int(epoch * 1000) % 1000:03d}Z"


def summarise_api(payload):
    """The few fields of a plugin's self-description worth carrying in a roster."""
    try:
        doc = json.loads(payload)
    except (ValueError, TypeError):
        return {}
    if not isinstance(doc, dict):
        return {}
    build = doc.get("build") if isinstance(doc.get("build"), dict) else {}
    plugin = doc.get("plugin") if isinstance(doc.get("plugin"), dict) else {}
    return {k: v for k, v in {
        "name": plugin.get("name") or doc.get("name"),
        "version": plugin.get("version") or build.get("plugin_version"),
        "contract_version": build.get("contract_version"),
    }.items() if v is not None}


class ComprehensiveMqttExchangeAgent:
    def __init__(self, broker=None, port=None, device_id="console_master",
                 demo_telemetry=False, telemetry=None):
        self.custom_broker = broker
        # Loopback telemetry (loopback_telemetry.py): packets_received is an
        # incoming/api document TAKEN into the roster; messages_published the
        # heartbeats (and --demo lines) the client accepted. Silent by default,
        # so a test or a --dry-run counts nothing and binds nothing.
        self.telemetry = telemetry or loopback_telemetry.Silent(TELEMETRY_AGENT)
        self.demo_telemetry = demo_telemetry
        self.custom_port = port
        self.device_id = device_id
        self.connected_broker = None
        self.connected_port = None
        self.client = None
        # token -> summary, from retained incoming/api documents. An empty
        # retained payload is a plugin retracting itself and leaves the roster.
        self.roster = {}
        self._roster_lock = threading.Lock()
        self.started_at = time.time()
        self.connected_at = self.started_at

    def find_working_broker(self):
        """Scans local and public MQTT brokers to find an active server."""
        if self.custom_broker:
            brokers_to_test = [(self.custom_broker, self.custom_port or 1883, "Custom Specified Broker")]
        else:
            brokers_to_test = MQTT_BROKERS

        print(f"🔍 Searching for an active MQTT broker ({exchange_bus.describe_auth()})...")
        for host, port, description in brokers_to_test:
            print(f"   • Testing {description} ({host}:{port})...", end=" ")
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.settimeout(2.5)
                result = sock.connect_ex((host, port))
                sock.close()
                if result == 0:
                    print("✅ OPEN!")
                    return host, port, description
                else:
                    print("❌ Unreachable")
            except Exception as e:
                print(f"❌ Failed ({e})")

        if self.custom_broker:
            # A broker NAMED on the command line is the one meant: keep it and let
            # connect_async retry it. Falling back to 127.0.0.1:1883 put a test run on the
            # live bench broker under the real agent's client id (2026-11-01).
            print(f"⚠️ {self.custom_broker}:{self.custom_port or 1883} unreachable — retrying it, never another broker")
            return self.custom_broker, self.custom_port or 1883, "Custom Specified Broker (retrying)"
        print("⚠️ No reachable broker found. Defaulting to local loopback (127.0.0.1:1883)...")
        return "127.0.0.1", 1883, "Local Loopback Fallback"

    def on_connect(self, client, userdata, flags, rc):
        if rc == 0:
            print(f"⚡ [MQTT Exchange Agent] Successfully connected to {self.connected_broker}:{self.connected_port}")
            
            # 🔒 NO `/control` SUBSCRIPTION. This agent used to subscribe to
            # `{base}/+/+/control` and print "Manager Control Executed" for each
            # message while executing nothing — it runs none of the managers.
            # A `<probe>/control` topic belongs to the process that runs the
            # probe (PLUGIN.DESKTOP_MONITOR, PLUGIN.SPACENAVIGATOR subscribe to
            # their own), and mqtt_db_manager.py already records every message.
            # (LOOSE-agent-mqtt-mqtt-agent)

            # The roster is read, not declared: every plugin's retained
            # self-description replays on subscribe.
            client.subscribe(API_FILTER, qos=1)
            self.publish_heartbeat()
        else:
            print(f"❌ [MQTT Exchange Agent] Connection failed with code: {rc}")

    def on_message(self, client, userdata, message):
        """One plugin's incoming/api document arrived (or was retracted)."""
        token = token_of(message.topic)
        if token is None:
            return
        self.telemetry.packet_received()
        with self._roster_lock:
            before = set(self.roster)
            if message.payload:
                self.roster[token] = summarise_api(message.payload)
            else:
                self.roster.pop(token, None)
            changed = set(self.roster) != before
        # The heartbeat carries the roster, so a plugin joining or leaving
        # republishes it; a plugin refreshing its document does not.
        if changed and self.client is not None:
            self.publish_heartbeat()

    def publish_heartbeat(self):
        """The retained ONLINE heartbeat, cancelled by the Last Will set in
        run() the moment this process dies without a DISCONNECT.

        🔒 NO MANAGER /config AND NO /status IS PUBLISHED, AND THAT IS THE POINT.
        This agent runs none of them; a retained `{"state": "ONLINE"}` for each
        was a standing false claim (PLAN-06.03), and a `<manager>/config` it
        wrote replaced the runner's own (measured 2026-10-25). It speaks only
        for itself."""
        self.telemetry.published(self.client.publish(
            self.heartbeat_topic(), json.dumps(self.heartbeat("online")), qos=1, retain=True))

    def publish_all_managers(self):
        """Kept for callers of the old name: it publishes the heartbeat only."""
        self.publish_heartbeat()

    def heartbeat_topic(self):
        return HEARTBEAT_TOPIC

    def heartbeat(self, status, will=False):
        """An AgentHeartbeat (contracts/src/heartbeat.ts, schemaVersion 1).

        `online` every BEAT_INTERVAL_S while running; `offline` as the Last
        Will and on a clean stop. On the will, `lastBeat` is the CONNECT time
        (the contract's H2: a will is composed once, at CONNECT) and no roster
        is claimed. The extra fields (device_id, broker, contract_version,
        active_managers, managers) are tolerated by the schema and carry the
        roster this agent observed at incoming/api."""
        with self._roster_lock:
            roster = {token: dict(info) for token, info in sorted(self.roster.items())}
        if status != "online":
            roster = {}
        return {
            "schemaVersion": 1,
            "agent": AGENT_ID,
            "status": status,
            "startedAt": iso(self.connected_at if will else self.started_at),
            "lastBeat": iso(self.connected_at if will else time.time()),
            "host": socket.gethostname(),
            "pid": os.getpid(),
            "device_id": self.device_id,
            "broker": f"{self.connected_broker}:{self.connected_port}",
            "contract_version": exchange_bus.CONTRACT_VERSION,
            "active_managers": len(roster),
            "managers": roster,
        }

    def beat_loop(self):
        """H3: re-publish the retained online beat every BEAT_INTERVAL_S, so a
        reader applying beatIsFresh sees it fresh; the will covers a death."""
        while True:
            time.sleep(BEAT_INTERVAL_S)
            if self.client is not None:
                try:
                    self.publish_heartbeat()
                except Exception as err:                       # pragma: no cover
                    print(f"⚠️ [MQTT Exchange Agent] beat failed: {err}")

    def publish_telemetry_loop(self):
        """⚠️ SYNTHETIC. Every number below is arithmetic on a step counter.

        `bldc_rpm`, `hall_sensor`, `proximity_mm`, the fader dB values - none of
        them is measured, none of them comes from hardware, and a consumer
        reading `bldc_rpm: 1245` off the bus has no way to tell it from a
        reading. It is the same defect as the retained ONLINE status this file
        no longer publishes, one layer down: the bus asserting something that is
        not true.

        So it is off unless asked for by name. `--demo` turns it on, and the
        word demo is in the flag so it cannot be enabled by accident.
        """
        if not self.demo_telemetry:
            print("   telemetry loop off - it is synthetic. Run with --demo to publish it.")
            while True:
                time.sleep(60)

        print("   ⚠️  publishing SYNTHETIC telemetry (--demo). These are not readings.")
        step = 0
        while True:
            time.sleep(1.5)
            step += 1

            # Publish continuous telemetry from every manager
            # ESP32 Telemetry
            esp32_topic = f"{DEMO_ROOT}/ESP32_Beskar2d2/telemetry"
            esp32_data = {
                "bldc_rpm": 1200 + (step % 10) * 45,
                "hall_sensor": round(2.5 + (step % 4) * 0.1, 2),
                "proximity_mm": 150 - (step % 8) * 5,
                "current_mA": round(120.5 + (step % 3) * 1.2, 1)
            }
            self.telemetry.published(self.client.publish(esp32_topic, json.dumps(esp32_data)))

            # HAL Fader Telemetry
            fader_topic = f"{DEMO_ROOT}/HAL_Fader/telemetry"
            fader_data = {
                "ch1_db": round(-6.0 + (step % 6) * 0.5, 1),
                "ch2_db": round(-12.0 + (step % 4) * 0.2, 1),
                "master_vca": round(0.707 + (step % 5) * 0.02, 3)
            }
            self.telemetry.published(self.client.publish(fader_topic, json.dumps(fader_data)))

    def run(self):
        host, port, description = self.find_working_broker()
        self.connected_broker = host
        self.connected_port = port

        print(f"🚀 Starting Bare Metal MQTT Exchange Agent on {description} ({host}:{port})...")
        self.client = exchange_bus.new_client(f"BareMetal_Exchange_{self.device_id}")
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message
        # 🔒 THE LAST WILL. The retained ONLINE heartbeat used to be published
        # once with no will, so after a crash or a kill the broker kept saying
        # ONLINE for a process that was gone — unreachable is dead, and the bus
        # must say so without the dead process's help. (LOOSE-agent-mqtt-mqtt-agent)
        self.connected_at = time.time()
        self.client.will_set(self.heartbeat_topic(), json.dumps(self.heartbeat("offline", will=True)),
                             qos=1, retain=True)

        try:
            # connect_async, not connect: a broker that is down at start is
            # retried by paho's loop thread (backoff 1 s..2 min) instead of
            # raising here and exiting — this printed "Retrying discovery..."
            # and then retried nothing. Alive with nothing taken is `running`
            # on the loopback, which is what it is.
            self.client.connect_async(host, port, 60)
            self.client.loop_start()
            threading.Thread(target=self.beat_loop, name="beat", daemon=True).start()
            self.publish_telemetry_loop()
        except KeyboardInterrupt:
            print("\n🛑 Stopping MQTT Exchange Agent...")
            # A clean DISCONNECT does not fire the will, so say OFFLINE ourselves.
            self.client.publish(self.heartbeat_topic(), json.dumps(self.heartbeat("offline")),
                                qos=1, retain=True).wait_for_publish(2)
            self.client.loop_stop()
            self.client.disconnect()
            print("✅ Agent stopped cleanly.")
        except Exception as e:
            self.telemetry.fatal(f"broker {host}:{port}: {e}")
            print(f"❌ Broker connection error ({e}). Exiting; the supervisor restarts this agent.")

def main():
    parser = argparse.ArgumentParser(description="Bare Metal Comprehensive MQTT Exchange Agent with Auto-Failover")
    parser.add_argument('--broker', default=None, help="MQTT Broker host IP/domain")
    parser.add_argument('--port', type=int, default=None, help="MQTT Broker port")
    parser.add_argument('--device-id', default="console_master", help="BareMetal hardware device identifier")
    parser.add_argument('--telemetry-port', type=int, default=None,
                        help="Serve GET /status + /telemetry on 127.0.0.1:PORT "
                             "(default: $APK_TELEMETRY_PORT, which the supervisor sets "
                             "from agents.json; neither = not served)")
    parser.add_argument('--dry-run', action='store_true', help="Run standalone verification without connecting")
    parser.add_argument('--demo', action='store_true',
                        help="Publish the SYNTHETIC telemetry loop. The numbers are "
                             "arithmetic on a step counter, not readings. Off by default.")
    args = parser.parse_args()

    if args.dry_run:
        print("✅ [OK] MQTT Agent standalone dry-run verification successful.")
        print(f"   No manager table: the roster is read from {API_FILTER}.")
        print(f"   Heartbeat at {HEARTBEAT_TOPIC}; brokers {[f'{h}:{p}' for h, p, _ in MQTT_BROKERS]}.")
        return
    telemetry = loopback_telemetry.start(
        TELEMETRY_AGENT, "MQTT hardware and manager exchange — bus to SQLite",
        exchange_bus.load_config(), port_flag=args.telemetry_port)
    agent = ComprehensiveMqttExchangeAgent(broker=args.broker, port=args.port,
                                           device_id=args.device_id,
                                           demo_telemetry=args.demo, telemetry=telemetry)
    agent.run()

if __name__ == '__main__':
    main()
