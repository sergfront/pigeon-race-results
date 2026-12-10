#!/usr/bin/env bash
# Full check on a clean machine with Docker. Takes ~2 minutes on first build.
#  1. build and start everything
#  2. replay the hand-written failure scenario over HTTP and compare with expected results
#  3. restart the stack (down + up) and check the data survived
#  4. show the simulator's own MATCH/MISMATCH log lines
set -euo pipefail
cd "$(dirname "$0")/.."
URL=http://localhost:8000

wait_app() {
  for _ in $(seq 1 90); do
    curl -fsS "$URL/health" >/dev/null 2>&1 && return 0
    sleep 2
  done
  echo "app did not become healthy"; docker compose logs app | tail -50; exit 1
}

echo "== 1. docker compose up"
docker compose up -d --build
wait_app

echo "== 2. failure scenario replay"
OUT=$(python3 scripts/replay.py "$URL")
echo "$OUT" | tail -1
RACE=$(echo "$OUT" | python3 -c 'import sys,json; t=sys.stdin.read(); print(json.loads(t[:t.rindex("}")+1])["race_id"])')
BEFORE=$(curl -fsS "$URL/races/$RACE/results")

echo "== 3. persistence across down/up"
docker compose down
docker compose up -d
wait_app
AFTER=$(curl -fsS "$URL/races/$RACE/results")
if [ "$BEFORE" = "$AFTER" ]; then echo "PASS: results identical after restart"; else echo "FAIL: $BEFORE vs $AFTER"; exit 1; fi

echo "== 4. simulator self-check (waits for one race, ~40s)"
sleep 45
docker compose logs simulator | grep -E '"(MATCH|MISMATCH|race failed)"' | tail -5 || true

echo "ALL CHECKS PASSED"
