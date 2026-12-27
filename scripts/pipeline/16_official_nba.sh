#!/usr/bin/env bash
# Capture official.nba.com: Last Two Minute reports and referee assignments.
#
# Stage 16 of the NBA stats raw pipeline. Every stage is independently
# runnable and idempotent -- run it directly, or let scripts/run_pipeline.sh
# sequence it. See RUNBOOK.md for the stage table.
#
# Source is official.nba.com, NOT stats.nba.com. A daily run asks for the
# finished days and listed reports that are not on disk, and again for the last
# 7 days: 25 to 80 requests, one to three minutes at the default pace. It is
# stopped after OFFICIAL_NBA_MAX_SECS (default 600; 0 = no limit), so a slow site
# cannot hold up the commit. Keep OFFICIAL_NBA_DELAY at 1 or more: that is the
# crawl delay the site asks for.
# History, by hand:
#   OFFICIAL_NBA_MAX_SECS=0 SEASONS=2016:2026 bash scripts/pipeline/16_official_nba.sh
#   then the reports the list pages leave out: the same with
#   SEASONS=2019:2022 OFFICIAL_NBA_ARGS=--probe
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
PYTHONUNBUFFERED=1 timeout "${OFFICIAL_NBA_MAX_SECS:-600}" \
  "$PY" python/nba_stats_08_official_nba.py ${SEASONS:-} ${OFFICIAL_NBA_ARGS:-}
