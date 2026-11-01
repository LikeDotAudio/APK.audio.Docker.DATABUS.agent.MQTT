#!/usr/bin/env bash
# Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
# MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
# ✅ This repo's checks, as one command (2026-10-30 audit, agent.MQTT #5).
#     ./check.sh
# Run by hand before a push — the root CI deliberately verifies nothing. No
# broker is needed and the runtime mqtt_exchange.db is never touched.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE" || exit 2
fail=0
python3 -m py_compile exchange_bus.py loopback_telemetry.py mqtt_agent.py mqtt_db_manager.py clear-retained-status.py \
    && echo "✅ py_compile" || { echo "❌ py_compile"; fail=$((fail + 1)); }
python3 mqtt_agent.py --dry-run >/dev/null && echo "✅ mqtt_agent.py --dry-run" \
    || { echo "❌ mqtt_agent.py --dry-run"; fail=$((fail + 1)); }
for t in test/check-*.py; do
    if python3 "$t" > /tmp/apk-agent-mqtt-check.$$ 2>&1; then echo "✅ $t"
    else echo "❌ $t"; sed 's/^/   /' /tmp/apk-agent-mqtt-check.$$; fail=$((fail + 1)); fi
done
rm -f /tmp/apk-agent-mqtt-check.$$
echo "— $fail failed"
[ "$fail" -eq 0 ]
