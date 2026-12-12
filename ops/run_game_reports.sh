#!/usr/bin/env bash
#
# run_game_reports.sh -- capture nba.com's Inside the Game "blueprint" game reports.
#
# One JSON per finished game (stage 05, python/nba_stats_05_game_reports.py):
#   nba_stats/json/blueprint/{END}/{game_id}.json
# Source: www.nba.com/inside-the-game/blueprint/{game_id}. NEVER stats.nba.com: the game
# ids come from the published schedule master (hoopR-nba-stats-data). Reports start with
# 2026-27 (END year 2027), preseason included.
#
# Runs on the Windows box (www.nba.com is verified only from a residential connection),
# sequentially, at most one request per GAME_REPORT_DELAY seconds (default 2). Resumable:
# a game already on disk is skipped, so the daily run fetches only the new games.
#
#   bash ops/run_game_reports.sh                      # current season, capture only
#   SEASON=2027 bash ops/run_game_reports.sh --check  # count what is left, no request
#   SYNC=1 COMMIT=1 bash ops/run_game_reports.sh      # the daily task: pull, capture, commit, push
# Watch it:
#   tail -f logs/game_reports.log
#
# Env (all optional):
#   SEASON                END-year season (default: the current one, October rolls forward)
#   GAME_REPORT_DELAY     seconds between request starts      (default 2)
#   GAME_REPORT_SCHEDULE  schedule master path or URL         (default the published one)
#   SYNC=1                git pull --rebase before the capture
#   COMMIT=1              commit nba_stats/json/blueprint/{SEASON} and push to main
#
# The Windows daily task (schtasks, see RUNBOOK.md) runs the SYNC=1 COMMIT=1 form from a
# dedicated sparse clone, so the commit carries game reports and nothing else.

set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO" || exit 1
. "$REPO/scripts/_venv.sh"
sdv_preflight sportsdataverse.nba.nba_inside_the_game curl_cffi

y=$(date -u +%Y); m=$(date -u +%m)
SEASON="${SEASON:-$(( 10#$m >= 10 ? y + 1 : y ))}"
export PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8
# sdv-py's own retries would come faster than the 2 s pace, and a store override would
# write outside the tree COMMIT=1 stages: pin both for this run.
export SDV_PY_NBA_STATS_RETRIES=0
unset SDV_PY_NBA_RAW_JSON_DIR

mkdir -p logs
LOG="logs/game_reports.log"
say() { echo "[$(date -u '+%F %T')Z] $*" | tee -a "$LOG"; }

# One run at a time on this machine, whichever clone it runs from (two would double the
# request rate). A lock whose holder died without its trap (killed task, reboot) is taken over.
LOCK="$HOME/.sdv_game_reports.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  holder=$(cat "$LOCK/pid" 2>/dev/null)
  if [ -n "$holder" ] && kill -0 "$holder" 2>/dev/null; then
    say "another run (pid $holder) holds $LOCK; exiting"; exit 1
  fi
  say "taking over a stale lock (pid ${holder:-unknown})"
fi
echo $$ >"$LOCK/pid"
trap 'rm -rf "$LOCK"' EXIT

if [ "${SYNC:-0}" = 1 ]; then
  # Start clean: a rebase an earlier run left half done, files a refused commit left staged.
  git rebase --abort 2>/dev/null
  git reset -q
  git pull --rebase --autostash --quiet origin main >>"$LOG" 2>&1 || {
    git rebase --abort 2>/dev/null; say "FATAL: git pull --rebase failed"; exit 1; }
fi

say "start: season=$SEASON delay=${GAME_REPORT_DELAY:-2}s"
"$SDV_PY" python/nba_stats_05_game_reports.py "$SEASON" "$@" 2>&1 | tee -a "$LOG"
rc=${PIPESTATUS[0]}
say "capture rc=$rc"

if [ "${COMMIT:-0}" = 1 ] && [ "$rc" -le 1 ]; then
  # rc 1 = some fetches failed; what did land is still worth committing.
  if [ -d "nba_stats/json/blueprint/$SEASON" ] && ! git add -- "nba_stats/json/blueprint/$SEASON" 2>>"$LOG"; then
    say "FATAL: git add failed (is nba_stats/json/blueprint in the sparse checkout?)"; exit 1
  fi
  if git diff --cached --quiet; then
    say "nothing new to commit"
  else
    git commit --quiet -m "NBA Stats Update (Start: $SEASON End: $SEASON)" || { say "FATAL: commit failed"; exit 1; }
  fi
  # Push whatever is ahead, including a commit an earlier run could not push.
  ahead=$(git rev-list --count origin/main..HEAD 2>/dev/null || echo 1)
  if [ "$ahead" -gt 0 ]; then
    pushed=0
    for _ in 1 2 3; do
      if git push --quiet origin HEAD:main >>"$LOG" 2>&1; then pushed=1; break; fi
      # another writer pushed first; a failed rebase is aborted so the next run starts clean
      git pull --rebase --autostash --quiet origin main >>"$LOG" 2>&1 || { git rebase --abort 2>/dev/null; break; }
    done
    [ "$pushed" = 1 ] && say "pushed $ahead commit(s) for $SEASON" || { say "FATAL: push failed"; rc=1; }
  fi
fi
echo "EXIT=$rc" | tee -a "$LOG"
exit "$rc"
