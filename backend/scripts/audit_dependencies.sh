#!/usr/bin/env bash
# Look up the locked dependencies of the backend in the advisory databases and fail on a known
# vulnerability. An advisory below is ignored only while no fixed version exists: once a fix is
# published, the audit fails again and the package is upgraded.
set -euo pipefail

cd "$(dirname "$0")/.."

# orjson, through langsmith and langgraph-sdk; the application does not call it directly.
NO_FIX_YET=(
    PYSEC-2026-4403
    PYSEC-2026-4404
    PYSEC-2026-4405
    PYSEC-2026-4406
)

args=()
for id in "${NO_FIX_YET[@]}"; do
    args+=(--ignore-until-fixed "$id")
done

uv audit --frozen --preview-features audit-command "${args[@]}"
