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
python3 test/check-manager-config-topics.py   # no System/Protocols/{token}/config written
python3 test/check-store-roundtrip.py          # schema + promotion round trip, temp DB
python3 mqtt_agent.py --dry-run                # registry loads
cargo run                                      # the stub crate builds
```

Smoke (`.apk.scripts/smoke.py`) checks only that HEAD is pushed — see
[SMOKE.md](../%F0%9F%A7%A9Manual%20and%20Artifacts/SMOKE.md).

## Not automated

- No CI workflow in this repository, and the root `ci.yml` does not run these two tests.
- The image is rebuilt by hand; nothing rebuilds BareMetal when this repo changes.
- The Last Will was verified by hand against a live broker (scratch namespace, `kill -9`), not by a test.
- The Rust stub is not built by any image or CI.
