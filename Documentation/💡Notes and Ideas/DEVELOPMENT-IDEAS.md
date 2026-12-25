# Development ideas: DATABUS.agent.MQTT

Directions that the code and history show. Roadmap items live only in the APK.audio root `roadmap.htm`.

- **Roster from the bus.** Plugins describe themselves at `incoming/api`, so the agent needs no table of managers.
- **One heartbeat shape.** The agent moved to the contracts' `AgentHeartbeat` at `System/Agents/...`.
- **A local tape beside the SQL capture.** The store is a node-side record; `Broker-SqlCapture` stays the main capture.
- **Policy in configuration.** Loud topics are left out by `ignore_topics`, not by code (ROAD-3457, ROAD-3467).
- **Probe-friendly agents.** Loopback `/status` and `/telemetry` let the supervisor read each agent (ROAD-3452).
