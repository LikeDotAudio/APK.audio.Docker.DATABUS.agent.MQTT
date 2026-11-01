# Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
# MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
"""📈 Loopback telemetry for the two roster agents here (ROAD-3452 / ROAD-3478).

`GET /status` and `GET /telemetry` on 127.0.0.1, the same documents as
apk-plugin-runner's loopback.rs and the Python runner's twin
(DISCOVERY.Engine/SRC/RUNNER/python/apk_plugin_runner.py), so NODE.BareMetal's
supervisor reads mqtt-exchange and mqtt-store with the one rule it reads every
other agent with — `apkaudio_contracts.baremetal_telemetry`, never spelled here.

WHY NOT IMPORT THE RUNNER. The node image does not carry RUNNER/python (only
the build stage sees DISCOVERY.Engine), and the runner's loopback is driven by
an agent.toml manifest these two scripts do not have. So this is the small
std-lib copy of the HTTP half; the state word still comes from contracts.

THE PORT is agents.json `telemetry.port`, handed to the child as
APK_TELEMETRY_PORT by the supervisor (agent_supervision.child_environment), or
`--telemetry-port` on the command line. Neither, or 0: nothing is served and
the supervisor reads `unknown`, which is then the truth. A taken port is said
on stderr and does not stop the agent.

THE COUNTERS (what each agent counts is in its own file):
  packets_received    MQTT messages actually TAKEN and acted on — the store:
                      rows written to mqtt_logs (ignored topics are not);
                      the exchange: incoming/api documents taken into the roster
  messages_published  publishes the client accepted (paho rc 0)
  publish_failures    publishes it refused
  unread_config_keys  config.ini keys present that no script here reads
"""

import json
import os
import sys
import threading
import time

PORT_ENV = "APK_TELEMETRY_PORT"

# What the scripts in this folder read from config.ini (its header says the
# same). A key present in the file and absent here is an unread key.
CONFIG_READS = {
    "mqtt": ("host", "tcp_port"),
    "database": ("log_retention_days", "batch_write_size", "ignore_topics"),
}


def unread_config_keys(config, reads=CONFIG_READS):
    """How many keys `config` (a ConfigParser) holds that nothing reads."""
    unread = 0
    for section in config.sections():
        known = set(reads.get(section, ()))
        unread += sum(1 for key in config[section] if key not in known)
    return unread


def chosen_port(flag, env):
    """`--telemetry-port` when given, else APK_TELEMETRY_PORT; 0/None is off."""
    for raw in (flag, env):
        if raw is None or str(raw).strip() == "":
            continue
        try:
            value = int(str(raw).strip())
        except ValueError:
            continue
        return value if 0 < value <= 65535 else None
    return None


class Telemetry:
    """The counters, the fatal word, and the two documents built from them."""

    def __init__(self, agent, title, rule, version="unknown", kind="service", status="live"):
        self.agent, self.title, self.rule = agent, title, rule
        self.version, self.kind, self.status = version, kind, status
        self.started = time.monotonic()
        self.fatal_reason = None
        self.unread = None
        self.port = None
        self._lock = threading.Lock()
        self._counts = {"packets_received": 0, "messages_published": 0, "publish_failures": 0}

    def packet_received(self):
        with self._lock:
            self._counts["packets_received"] += 1

    def published(self, info):
        """Count one publish from paho's return (MQTTMessageInfo or a bool).
        Returns the same value, so a call site can wrap its publish."""
        rc = getattr(info, "rc", None)
        accepted = (rc == 0) if rc is not None else bool(info)
        with self._lock:
            self._counts["messages_published" if accepted else "publish_failures"] += 1
        return info

    def fatal(self, reason):
        if self.fatal_reason is None:
            self.fatal_reason = str(reason)

    def counters(self):
        with self._lock:
            snapshot = dict(self._counts)
        snapshot["unread_config_keys"] = self.unread
        return snapshot

    def state(self, counted=None):
        counted = counted or self.counters()
        return self.rule.derive_state(False, self.fatal_reason is not None, counted["packets_received"])

    def telemetry_document(self):
        counted = self.counters()
        return {"schemaVersion": self.rule.SCHEMA_VERSION, "agent": self.agent, "kind": self.kind,
                "status": self.status, "title": self.title, "version": self.version,
                "state": self.state(counted), "reason": self.fatal_reason,
                "uptime_s": int(time.monotonic() - self.started), "counters": counted}

    def status_document(self):
        return {"schemaVersion": self.rule.SCHEMA_VERSION, "agent": self.agent,
                "state": self.state(), "reason": self.fatal_reason}

    def route(self, method, path):
        """(status, body) — loopback.rs's `route`, answer for answer."""
        routes = [self.rule.ROUTE_STATUS, self.rule.ROUTE_TELEMETRY]
        if method != "GET":
            return 405, {"error": "GET only", "routes": routes}
        path = path.split("?", 1)[0]
        if path == self.rule.ROUTE_STATUS:
            return 200, self.status_document()
        if path == self.rule.ROUTE_TELEMETRY:
            return 200, self.telemetry_document()
        return 404, {"error": "no such route", "routes": routes}

    def serve(self, port):
        """Bind 127.0.0.1:`port` and answer on a daemon thread. The port, or None."""
        from http.server import BaseHTTPRequestHandler, HTTPServer
        telemetry = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self):
                code, body = telemetry.route(self.command, self.path)
                data = json.dumps(body).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = _answer

            def log_message(self, *args):             # the supervisor asks every 5 s
                pass

        try:
            server = HTTPServer((self.rule.LOOPBACK_BIND, port), Handler)
        except OSError as error:
            print(f"⚠️  [{self.agent}] loopback telemetry NOT served — "
                  f"{self.rule.LOOPBACK_BIND}:{port}: {error}", file=sys.stderr)
            return None
        self.port = port
        threading.Thread(target=server.serve_forever, name=f"{self.agent}:loopback",
                         daemon=True).start()
        print(f"📈 [{self.agent}] loopback telemetry on http://{self.rule.LOOPBACK_BIND}:{port}/telemetry")
        return port


class Silent(Telemetry):
    """Counts and serves nothing: no contracts rule, so no word to say."""

    def __init__(self, agent):
        self.agent, self.port, self.fatal_reason = agent, None, None

    def packet_received(self):
        pass

    def published(self, info):
        return info

    def fatal(self, reason):
        pass

    def serve(self, port):
        return None


def start(agent, title, config, port_flag=None, env=None):
    """A Telemetry for `agent`, serving when a port is given. Always returns an
    object with packet_received / published / fatal, so callers never branch."""
    import exchange_bus
    env = os.environ if env is None else env
    exchange_bus.contracts()                            # puts contracts/python on sys.path
    try:
        from apkaudio_contracts import baremetal_telemetry as rule
    except Exception:                                   # noqa: BLE001
        rule = None
    port = chosen_port(port_flag, env.get(PORT_ENV))
    if rule is None:
        if port:
            print(f"⚠️  [{agent}] loopback telemetry NOT served — apkaudio_contracts "
                  f"has no baremetal_telemetry here", file=sys.stderr)
        return Silent(agent)
    # The image rev NODE.BareMetal's Dockerfile stamps (the supervisor's
    # heartbeat `version` too); a checkout says unknown, which it is.
    telemetry = Telemetry(agent, title, rule, version=env.get("APK_IMAGE_REV") or "unknown")
    telemetry.unread = unread_config_keys(config)
    if port:
        telemetry.serve(port)
    return telemetry
