#!/usr/bin/env bash
#
# run_inside_the_game.sh -- capture the nba.com "Inside the Game" season payloads.
#
# Six season-level endpoints (sdv-py #1598): shotqualityleaders, gravityleaders,
# leverageleaders, zonedefenseteamleaders (type=defense AND type=offense),
# handlescore (one call = the whole season), dunkscoreleaders. Regular Season and
# Playoffs. This is stage 01 narrowed with --endpoints, so the files land where
# the daily sweep would put them:
#   nba_stats/json/{endpoint}/{END}/{variant}.json   e.g. gravityleaders/2026/regular-season.json
#
# Seasons are END years: 2025:2027 = 2024-25 .. 2026-27. The per-endpoint floors
# in _capture_runtime.py drop what does not exist (2024-25 is dunk score only),
# so the range never asks for a season that answers HTTP 500.
#
# Run from a RESIDENTIAL IP, in your own terminal (Git Bash):
#   bash ops/run_inside_the_game.sh
# Watch it from a second terminal:
#   tail -f logs/inside_the_game.log
#
# Resumable: a payload already on disk is skipped, so re-running after a crash or
# Ctrl-C only fetches what is missing (SEASON_REFRESH=1 re-fetches everything,
# e.g. to advance the in-progress season). Ctrl-C is safe: writes are atomic, so
# an interrupted call leaves no half file.
#
# Env (all optional; pace is env-only, never hardcoded):
#   SEASONS            END-year season or LO:HI            (default 2025:2027)
#   STATS_RATE_HITS    calls allowed per window             (default 1)
#   STATS_RATE_WINDOW  window length in seconds             (default 3)
#   SDV_PY_NBA_STATS_TIMEOUT  per-request timeout, seconds  (default 90)
#   USE_PROXY=1        go through the ProxyBonanza pool; PROXY_ENDPOINT/KEY/PKG are
#                      read from ~/.Renviron (then ~/Documents/.Renviron) into this
#                      one command's environment only, and never printed.
#   SEASON_REFRESH=1   re-fetch payloads that already exist.
#
# Needs sdv-py with the #1598 wrappers in .venv: after pulling a lock bump, run
# `uv sync` once (stage 01 exits 2, "names no season endpoint", until you do).
#
# Afterwards, commit what landed (one commit per season, pushed to main):
#   bash ops/commit_raw_json.sh

set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO" || exit 1
. "$REPO/scripts/_venv.sh"
sdv_preflight sportsdataverse.scrape.stats curl_cffi

SEASONS="${SEASONS:-2025:2027}"
ENDPOINTS="shotqualityleaders,gravityleaders,leverageleaders,zonedefenseteamleaders,handlescore,dunkscoreleaders"
export STATS_RATE_HITS="${STATS_RATE_HITS:-1}"
export STATS_RATE_WINDOW="${STATS_RATE_WINDOW:-3}"
export SDV_PY_NBA_STATS_TIMEOUT="${SDV_PY_NBA_STATS_TIMEOUT:-90}"
export PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8

mkdir -p logs
LOG="logs/inside_the_game.log"
say() { echo "[$(date -u '+%F %T')Z] $*" | tee -a "$LOG"; }

# Value of NAME from the first .Renviron that sets it, quotes stripped. Never echoed.
renv() {
  local f v
  for f in "$HOME/.Renviron" "$HOME/Documents/.Renviron"; do
    [ -f "$f" ] || continue
    v=$(grep -E "^[[:space:]]*$1[[:space:]]*=" "$f" | tail -1 |
      sed -E "s/^[^=]*=[[:space:]]*//; s/\r\$//; s/^[\"']//; s/[\"'][[:space:]]*\$//")
    [ -n "$v" ] && { printf '%s' "$v"; return 0; }
  done
  return 1
}

trap 'say "interrupted (Ctrl-C); re-run the same command to resume"' INT

say "start: seasons=$SEASONS rate=${STATS_RATE_HITS}/${STATS_RATE_WINDOW}s timeout=${SDV_PY_NBA_STATS_TIMEOUT}s proxy=${USE_PROXY:-0}"
if [ "${USE_PROXY:-0}" = 1 ]; then
  pe=$(renv PROXY_ENDPOINT) && pk=$(renv PROXY_KEY) && pp=$(renv PROXY_PKG) || {
    say "FATAL: USE_PROXY=1 but PROXY_ENDPOINT/PROXY_KEY/PROXY_PKG are not all set in ~/.Renviron"
    echo "EXIT=1" | tee -a "$LOG"
    exit 1
  }
  PROXY_ENDPOINT="$pe" PROXY_KEY="$pk" PROXY_PKG="$pp" \
    "$SDV_PY" python/nba_stats_01_season_endpoints.py --endpoints="$ENDPOINTS" "$SEASONS" 2>&1 | tee -a "$LOG"
  rc=${PIPESTATUS[0]}
  unset pe pk pp
else
  "$SDV_PY" python/nba_stats_01_season_endpoints.py --no-proxy --endpoints="$ENDPOINTS" "$SEASONS" 2>&1 | tee -a "$LOG"
  rc=${PIPESTATUS[0]}
fi
[ "$rc" = 2 ] && say "rc=2: if the log says 'names no season endpoint', run uv sync (the venv predates the #1598 wrappers)"
say "done: rc=$rc (commit with: bash ops/commit_raw_json.sh)"
echo "EXIT=$rc" | tee -a "$LOG"
exit "$rc"
