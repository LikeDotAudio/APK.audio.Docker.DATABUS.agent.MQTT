# Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
# MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
"""🔌 What the three scripts here share: config, contracts, one way to connect.

OWNS (2026-10-30 audit, agent.MQTT #2 #4 #8):
  · load_config()     config.ini beside this file, parsed once per call
  · contracts()       the apkaudio_contracts package, or None
  · ROOT / SYSTEM / PROTOCOLS / HEARTBEAT_TOPIC
                      topic roots from the contracts, not from config.ini
  · broker_candidates(config, host, port)
                      configured broker, then loopback — no public fallback
  · credentials()     APK_MQTT_USERNAME / APK_MQTT_PASSWORD, both or anonymous
  · new_client(id)    a paho client, either callback API, credentials applied

MUST NOT import mqtt_agent, mqtt_db_manager or clear-retained-status: each of
those imports this, and clear-retained-status used to import mqtt_agent and
run its module-level config load just to read two constants.

WHERE THE CONTRACTS COME FROM. Installed (`pip install contracts/python`) is
first. Otherwise the nearest ancestor directory holding
`contracts/python/apkaudio_contracts` is put on sys.path: in a checkout that is
the monorepo root, and in the NODE.BareMetal image it is /app/BareMetal, which
stages the package there (its Dockerfile, "THE PYTHON CONTRACT"). With neither,
the literal "APK.audio" root and the same both-or-anonymous rule apply, so a
bare copy of this folder still runs.
"""

import configparser
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(HERE, "config.ini")


def load_config():
    config = configparser.ConfigParser()
    if os.path.exists(CONFIG_FILE):
        config.read(CONFIG_FILE)
    return config


def contracts():
    """The apkaudio_contracts module, or None."""
    try:
        import apkaudio_contracts
        return apkaudio_contracts
    except ImportError:
        pass
    folder = HERE
    while True:
        candidate = os.path.join(folder, "contracts", "python")
        if os.path.isdir(os.path.join(candidate, "apkaudio_contracts")):
            if candidate not in sys.path:
                sys.path.insert(0, candidate)
            try:
                import apkaudio_contracts
                return apkaudio_contracts
            except ImportError:
                return None
        parent = os.path.dirname(folder)
        if parent == folder:
            return None
        folder = parent


_contracts = contracts()
ROOT = getattr(_contracts, "ROOT", "APK.audio")
# Which edition of the contracts this process speaks, carried in the heartbeat
# so a reader can tell; None when the package was not found.
CONTRACT_VERSION = getattr(_contracts, "CONTRACT_VERSION", None)
SYSTEM = f"{ROOT}/System"
PROTOCOLS = f"{SYSTEM}/Protocols"
# THE AGENT'S LIVENESS, AS AN AgentHeartbeat (SDK/contracts audit BM-04/BM-06):
# retained at the contracts' `agents` family, System/Agents/<agent>, not the
# undeclared System/Heartbeat this agent used until 2026-10-30 (LEGACY_HEARTBEAT,
# cleared by clear-retained-status.py). AGENT_ID matches ^[A-Za-z0-9_-]+$.
AGENT_ID = "BareMetal_MQTT_Exchange"
LEGACY_HEARTBEAT = f"{SYSTEM}/Heartbeat"
# contracts/src/heartbeat-rule.ts BEAT_INTERVAL_MS (10 000); the Python binding
# does not export it yet, so the same number is used unless it does.
BEAT_INTERVAL_S = getattr(_contracts, "BEAT_INTERVAL_MS", 10_000) / 1000.0


def contract_topic(family, fallback, **args):
    """apkaudio_contracts.families.topic(family, **args), or `fallback`."""
    try:
        from apkaudio_contracts import families
        return families.topic(family, **args)
    except Exception:
        return fallback


HEARTBEAT_TOPIC = contract_topic("agents", f"{SYSTEM}/Agents/{AGENT_ID}", agent=AGENT_ID)
LEAF_API = getattr(getattr(_contracts, "topics", None), "LEAF_API", "api")
INCOMING = getattr(_contracts, "DIR_INCOMING", "incoming")
# Every plugin's retained self-description (plugin-api-over-bus): one document
# per token at System/Protocols/<token>/incoming/api.
API_FILTER = f"{PROTOCOLS}/+/{INCOMING}/{LEAF_API}"
LOOPBACK = ("127.0.0.1", 1883)


def broker_candidates(config=None, host=None, port=None):
    """[(host, port, description)] to try in order. An explicit host wins;
    then config.ini `[mqtt] host:tcp_port`; then the loopback. Never public."""
    if host:
        return [(host, int(port or 1883), "Specified Broker")]
    config = config or load_config()
    configured = (config.get("mqtt", "host", fallback=LOOPBACK[0]),
                  config.getint("mqtt", "tcp_port", fallback=LOOPBACK[1]))
    found = [(configured[0], configured[1], "Configured Broker")]
    if configured != LOOPBACK:
        found.append((LOOPBACK[0], LOOPBACK[1], "Local Loopback Broker"))
    return found


def credentials(env=None):
    """(username, password) when both APK_MQTT_* are set, else None."""
    env = os.environ if env is None else env
    auth = getattr(_contracts, "broker_auth", None)
    if auth is None:
        try:
            from apkaudio_contracts import broker_auth as auth
        except ImportError:
            auth = None
    if auth is not None:
        return auth.credentials(env)
    user, password = env.get("APK_MQTT_USERNAME") or "", env.get("APK_MQTT_PASSWORD") or ""
    return (user, password) if user.strip() and password else None


def new_client(client_id):
    """A paho client with the bench credentials applied. VERSION1 callbacks,
    which every handler here is written for; the bare constructor on paho 1.x."""
    import paho.mqtt.client as mqtt
    try:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1, client_id=client_id)
    except (AttributeError, TypeError):
        client = mqtt.Client(client_id=client_id)
    creds = credentials()
    if creds:
        client.username_pw_set(creds[0], creds[1])
    return client


def describe_auth():
    """How the next connect authenticates, for a log line. Never the password."""
    creds = credentials()
    return f"as {creds[0]}" if creds else "anonymously"
