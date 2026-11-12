# Delivery — DATABUS.agent.MQTT

How it is built, tested and shipped, and where it lands.

← [Wiki home](../README.md)

## Where it lands

Inside the **BareMetal node image** (`PODS/POD.THICK/NODE.BareMetal/Docker/Dockerfile`):

```dockerfile
COPY ["PODS/POD.databus/DATABUS.agent.MQTT", "./BareMetal/Storage:MQTT"]
```

with `APK_MQTT_DB=/var/lib/apkaudio/mqtt_exchange.db` set in the same Dockerfile so the database lives on
the node's state volume (`docker-compose.yml` there). The build context is the APK.audio root, whose
`.dockerignore` drops `**/__pycache__` and `**/target`. The two agents are started by the node's
`agents.json` (`mqtt-exchange`, `mqtt-store`). There is no port, no URL and no image of its own.

## Build and ship

1. Commit here; push this submodule to `LikeDotAudio/APK.audio.Docker.DATABUS.agent.MQTT` (by hand, or by
   `.apk.scripts/deploy_all.py` at the monorepo root, which pushes every submodule).
2. Bump the submodule pointer in the APK.audio root.
3. Rebuild the node: `PODS/POD.manager/MANAGER.Docktor/K8/up-stack.sh NODE.BareMetal` (or from the
   DockTor dashboard).

## Test

```sh
./check.sh     # py_compile, --dry-run, and every test/check-*.py — no broker, no runtime DB
```

Smoke (`.apk.scripts/smoke.py`) checks only that HEAD is pushed — see
[SMOKE.md](../%F0%9F%A7%A9Manual%20and%20Artifacts/SMOKE.md).

## Not automated

- No CI workflow in this repository, and the root `ci.yml` does not run these two tests.
- The image is rebuilt by hand; nothing rebuilds BareMetal when this repo changes.
- The Last Will was verified by hand against a live broker (scratch namespace, `kill -9`), not by a test.

## Delivered 2026-11-01

From this repository's own commits (the commit message is the record):

- ROAD-3452: mqtt-exchange and mqtt-store serve loopback telemetry (`3b5864d`)
- mqtt_agent: a broker named with --broker is retried, never swapped for 127.0.0.1:1883 (`93b5698`)

## Delivered from the 2026-10-30 audit

Part of the NODE.BareMetal image (agents `mqtt-exchange`, `mqtt-store`); takes effect when the owner rebuilds
`NODE.BareMetal`. Verified with `./check.sh` (5 lanes, 0 failed) and a read-only `clear-retained-status.py --list`
against the live broker.

- **Hard-coded MANAGERS table removed** — `mqtt_agent.py` no longer carries the 14-entry table and
  `config.ini [hardware_managers]` is gone; the agent subscribes to `APK.audio/System/Protocols/+/incoming/api`
  and reports the plugins that described themselves as `managers`/`active_managers` in its retained heartbeat.
  It owns no manager, so it now writes no `<manager>/config` at all (it used to write four under
  `System/BareMetal/`). Pinned by `test/check-manager-config-topics.py` and the new `test/check-heartbeat.py`.
  The four retained configs the old agent left are listed by `clear-retained-status.py --list` (needs owner:
  `--clear` after the node is rebuilt — PROTOCOL.discovery.NMOS's bridge will then withdraw the
  ESP32_Beskar2d2 / HAL_Fader declarations, which nothing runs).
- **Broker credentials** — new `exchange_bus.py` is the one connect helper for all three scripts:
  `new_client()` applies `APK_MQTT_USERNAME`/`APK_MQTT_PASSWORD` (both or anonymous, via
  `apkaudio_contracts.broker_auth`). Checked in `test/check-store-roundtrip.py`.
- **log_retention_days implemented, batch_write_size read** — `MqttDatabaseManager.prune()` deletes
  `mqtt_logs`/`telemetry_history` rows older than the configured days at start and hourly; the commit size is
  `[database] batch_write_size` instead of a hard-coded 500. Every remaining `config.ini` key is read; the inert
  ones were removed. Checked in `test/check-store-roundtrip.py` (aged rows pruned, new kept, 0 keeps all).
- **Topic roots from apkaudio_contracts** — `exchange_bus.py` takes `ROOT`, the `incoming`/`api` leaves and
  `broker_auth` from the contracts package (installed, or the nearest ancestor `contracts/python`); the
  `[topics]` section is gone.
- **One check command + heartbeat payload test** — `./check.sh` runs py_compile, `--dry-run` and every
  `test/check-*.py`; `test/check-heartbeat.py` pins the heartbeat keys, the roster, retraction and the Last Will
  shape. (No new CI gating: the root CI verifies nothing by design.)
- **Deployment contract owned here** — ARCHITECTURE.md "Install contract" states the files, Python,
  `requirements.txt` (new), contracts, environment, entry points and restart policy any host must provide;
  NODE.BareMetal's COPY is the one host and is described against it. Kept by design: no image of its own —
  both scripts are roster agents of the node supervisor, which owns their restart and state volume.
- **Cross-script import removed** — `clear-retained-status.py` imports `exchange_bus`, not `mqtt_agent`, and
  carries the old agent's 14 topics as history (`LEGACY_MANAGER_TOPICS`); a `/config` is cleared only when it has
  the old agent's own shape.

### From the SDK/contracts audit (2026-10-30, LOOSE-sdk-databus-agent-mqtt)

- **BM-02 broker credentials** — delivered in the round above: `exchange_bus.new_client()` applies
  `APK_MQTT_USERNAME`/`APK_MQTT_PASSWORD` through `apkaudio_contracts.broker_auth.credentials()` for all three
  sessions (agent, store, clearer).
- **BM-04 AgentHeartbeat** — the heartbeat is now an AgentHeartbeat: `schemaVersion` 1, agent
  `BareMetal_MQTT_Exchange`, lowercase `online`/`offline`, ISO `startedAt`/`lastBeat`, `host`, `pid` (the roster
  rides as tolerated extra fields); re-published retained every 10 s (`BEAT_INTERVAL_MS`) by `beat_loop()`; the
  Last Will is `offline` with `lastBeat` = connect time (H2). `test/check-heartbeat.py` validates it with rules it
  first proves against all 9 `contracts/vectors/payloads/AgentHeartbeat` valid/invalid vectors.
- **BM-06 declared topics** — the heartbeat moved from the undeclared `APK.audio/System/Heartbeat` to
  `APK.audio/System/Agents/BareMetal_MQTT_Exchange`, built with `apkaudio_contracts.families.topic('agents', …)`;
  manager topics no longer exist (no table) and the `[topics]` keys were deleted in the round above. Needs owner:
  run `clear-retained-status.py --clear` after the node rebuild — it now also retracts the old retained
  `System/Heartbeat` (only when it carries the old agent id). DockTor's `K8/topics.sh` attributes the new agent id
  to Node-BareMetal (same batch).

### Go-live (2026-10-30)

- Node-BareMetal was rebuilt with this agent (AgentHeartbeat at `System/Agents/BareMetal_MQTT_Exchange`).
- **Stale retained documents cleared** — `clear-retained-status.py --clear` run on the live broker (as the operator identity) after the go-live: 5 cleared (four old `System/BareMetal/*/config` and the old `System/Heartbeat`); a re-run of `--list` shows nothing retained.

## Releases
- **Released `2.0.0`, tag `v2.0.0`** (2026-11-01, ROAD-3452, the owner's V2) — no SDK pin; every manifest says 2.0.0; GitHub release `v2.0.0`.
