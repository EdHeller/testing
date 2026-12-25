#!/bin/bash
# Regenerates the generated part of the campaign. Needs about SECONDS_PER_PART (default 1300) seconds on 4 cores.
# The physics or generator changed? Run this again, or the recorded solutions may no longer win.
set -e
cd "$(dirname "$0")/.."
out=$(mktemp -d)
CURATE=$out RECORD=$out CURATE_SECONDS=${SECONDS_PER_PART:-1300} ./gradlew testDebugUnitTest --tests '*Curator*' --rerun
AUDIT=$out ./gradlew testDebugUnitTest --tests '*Curator*' --rerun
python3 tools/pack.py "$out" "${LEVELS:-80}"
