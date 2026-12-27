#!/usr/bin/env bash
# Capture official.nba.com: Last Two Minute reports and referee assignments.
#
# Stage 16 of the NBA stats raw pipeline. Every stage is independently
# runnable and idempotent -- run it directly, or let scripts/run_pipeline.sh
# sequence it. See RUNBOOK.md for the stage table.
#
# NOT in any mode's default list yet: run it with `-k 16`, or add 16 to the daily
# STAGES (before 40, which commits what it saved) to switch it on.
#
# Source is official.nba.com, NOT stats.nba.com. A daily run asks for the
# finished days and listed reports that are not on disk, and again for the last
# 7 days: about 30 requests, a minute at the default pace.
# History, by hand:  SEASONS=2016:2026 bash scripts/pipeline/16_official_nba.sh
#   then the reports the list pages leave out:  SEASONS=2019:2022 OFFICIAL_NBA_ARGS=--probe bash ...
#
# Contract shared by every stage:
#   * reads SEASONS (e.g. "2026" or "2016:2026") from the environment
#   * resolves its interpreter through scripts/_venv.sh -- never `uv run`
#   * exits non-zero on failure so the orchestrator can stop the chain
set -uo pipefail

STAGE="16_official_nba"
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO" || exit 1

# shellcheck source=scripts/_venv.sh
. "$REPO/scripts/_venv.sh"
PY="$SDV_PY"

# A blocked or dead proxy is answered by the next one, not by retrying it for minutes.
export SDV_PY_HTTP_RETRIES="${SDV_PY_HTTP_RETRIES:-2}"
echo "[$STAGE] official.nba.com reports and assignments: ${SEASONS:-current season}"
# shellcheck disable=SC2086
PYTHONUNBUFFERED=1 "$PY" python/nba_stats_08_official_nba.py ${SEASONS:-} ${OFFICIAL_NBA_ARGS:-}
