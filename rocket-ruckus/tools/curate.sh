#!/bin/bash
# Finds new levels, adds them to the campaign and sorts the whole campaign from easy to hard.
# SECONDS_PER_PART: how long to search, on 4 cores. 0 skips the search and only checks, repairs and sorts,
# which is what you want after changing the physics. SEED: use a new one each time to get different levels.
set -e
cd "$(dirname "$0")/.."
out=$(mktemp -d)
run() { ./gradlew testDebugUnitTest --tests '*Curator*' --rerun; }
if [ "${SECONDS_PER_PART:-1300}" != 0 ]; then
    CURATE=$out CURATE_SECONDS=${SECONDS_PER_PART:-1300} CURATE_SEED=${SEED:-$RANDOM} run
    python3 tools/pack.py add "$out"
    # LevelOrder must know every id before the next steps, in any order.
    n=$(($(wc -l < app/src/test/resources/solutions.txt)))
    printf 'package io.rocketruckus.game\n\nobject LevelOrder {\n    val ids = List(%s) { it }\n}\n' "$n" > app/src/main/java/io/rocketruckus/game/LevelOrder.kt
fi
RECORD=$out RATE=$out run
python3 tools/pack.py record "$out"
python3 tools/pack.py order "$out"
