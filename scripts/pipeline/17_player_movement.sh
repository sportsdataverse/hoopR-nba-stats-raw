#!/usr/bin/env bash
# Save the transaction logs of the NBA, the G League and the WNBA.
#
# Stage 17 of the NBA stats raw pipeline, and NOT in any mode's stage list: a
# daily job of its own runs it all year, because the daily mode rests in August
# and September (hoopR-nba-stats-data scripts/daily_transactions.sh):
#   bash scripts/run_pipeline.sh -k 17   # then -k 40, which commits
# Three requests, a few seconds. A failed league fails the stage; the others are saved.
#
# Contract shared by every stage:
#   * resolves its interpreter through scripts/_venv.sh -- never `uv run`
#   * exits non-zero on failure so the orchestrator can stop the chain
set -uo pipefail

STAGE="17_player_movement"
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO" || exit 1

# shellcheck source=scripts/_venv.sh
. "$REPO/scripts/_venv.sh"
PY="$SDV_PY"

echo "[$STAGE] NBA, G League and WNBA transaction logs"
PYTHONUNBUFFERED=1 timeout 900 "$PY" python/nba_stats_09_player_movement.py
