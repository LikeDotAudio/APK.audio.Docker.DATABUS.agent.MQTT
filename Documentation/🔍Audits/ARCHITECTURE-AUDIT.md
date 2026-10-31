# 🔍 Architecture audit — DATABUS.agent.MQTT (2026-10-30)

Audited against the APK.audio multi-repo architecture standard: coupling, boundaries, duplication, contracts.
← [Audits](INDEX.md) · Improvements: [🛣Roadmap/IMPROVEMENTS.md](../%F0%9F%9B%A3Roadmap/IMPROVEMENTS.md)

## Bounded context
The bare-metal node's MQTT exchange: `mqtt_agent.py` publishes a retained master heartbeat (with Last Will) and per-manager config documents for a fixed manager table; `mqtt_db_manager.py` subscribes to `#` and logs every message into SQLite (`mqtt_exchange.db`); `clear-retained-status.py` deletes stale retained statuses. Python + paho + sqlite3, ~920 lines. No image of its own — NODE.BareMetal COPYs it in.

Sampled: every tracked file — the three scripts, `config.ini`, both `test/` checks, `Documentation/CONTRACTS.md` — and the NODE.BareMetal Dockerfile line that bakes it.

## Context map
| Talks to | How (topic / endpoint / file / import) | Relationship |
|---|---|---|
| NODE.BareMetal | its Dockerfile `COPY ["PODS/POD.databus/DATABUS.agent.MQTT", "./BareMetal/Storage:MQTT"]` (`NODE.BareMetal/Docker/Dockerfile:306`); `APK_MQTT_DB` points the DB at its state volume | Customer–Supplier (host image) |
| MQTT bus (heartbeat) | retained `APK.audio/System/Heartbeat…` ONLINE / LWT OFFLINE | Published Language |
| MQTT bus (manager configs) | retained `<manager topic>/config` for `MANAGERS` entries not owned by a runner (`mqtt_agent.py:96`) | Published Language (shared tree) |
| MQTT bus (logging) | subscribes `#` (`mqtt_db_manager.py:201`) | Conformist (reads everyone) |
| Plugin runners / orchestrator | must not be overwritten — `owns_config_topic` skips their `System/Protocols/{token}/config` | Partnership (implicit) |
| SQLite `mqtt_exchange.db` | tables `mqtt_logs`, `manager_configs`, `telemetry_history` (`mqtt_db_manager.py:110-132`) | private store |

## Scorecard
| Category | Score (0–3) | Finding |
|---|---|---|
| Coupling & Cohesion | 3 | No outward file references; the install contract is stated here (ARCHITECTURE.md) and NODE.BareMetal is its one host; the three scripts share `exchange_bus.py` and nothing else. |
| Boundary Integrity | 3 | One connect helper with the house credential rule; publishes only its own heartbeat. |
| Duplication Control | 3 | No manager table — the roster is read from `incoming/api`; topic roots from `apkaudio_contracts`. |
| Testing & Contracts | 3 | `./check.sh`: config-topic, heartbeat-shape and store round-trip checks, no broker. |
| Change management | 3 | Every config key is read, retention is implemented, and the heartbeat carries `contract_version`. |
Score key: 3 meets the standard · 2 minor gaps · 1 significant gaps · 0 absent / violated.

## Findings
1. **Good — stopped lying on the bus.** No retained ONLINE status for managers it does not run, synthetic telemetry only with `--demo`, a Last Will on the heartbeat, and no public-broker fallback ([mqtt_agent.py](../../mqtt_agent.py) header, PLAN-06.01). Since this audit it also writes no `<manager>/config`.
2. **Good — guarded against the multi-writer bug.** `owns_config_topic` keeps it off runner-owned `System/Protocols/{token}/config`, and [test/check-manager-config-topics.py](../../test/check-manager-config-topics.py) pins that.
3. **Good — store round-trip test.** [test/check-store-roundtrip.py](../../test/check-store-roundtrip.py) exercises the batched writer and retention on a temporary DB, never the runtime file.

4. **Stale retained documents from the old agent.** Five remain on the live broker (`clear-retained-status.py --list`). Needs owner: run `clear-retained-status.py --clear` once.

Findings 4–8 of this audit were delivered — see [🌍Publishing/DELIVERY.md](../%F0%9F%8C%8DPublishing/DELIVERY.md).
