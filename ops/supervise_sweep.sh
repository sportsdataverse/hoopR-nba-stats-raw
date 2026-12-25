#!/usr/bin/env bash
#
# supervise_sweep.sh
#
# Keep the capture stages (scripts/run_pipeline.sh, stages 10, 11 and 12) alive:
# relaunch when they fail or die, stop once they all exit 0, give up after
# MAX_RESTARTS so a real crash loop surfaces instead of spinning forever. The sweep is
# idempotent (on-disk payloads are skipped) so each restart resumes.
#
# Runs the sweep in the foreground of THIS shell so a silent process death is
# detected immediately (the failure mode that once left the sweep idle for an
# hour). Launch under tmux/nohup so it survives an SSH disconnect.
#
# Usage: tmux new-session -d -s sweepsup 'bash ops/supervise_sweep.sh 1996:2025'
set -u

# PY: the venv carrying sportsdataverse (the raw store) + curl_cffi. Defaults
# to this repo's own .venv; SWEEP_PY still overrides for other pairs.
REPO="$(cd "$(dirname "$0")/.." && pwd)"
export NBA_VENV_PYTHON="${SWEEP_PY:-${NBA_VENV_PYTHON:-}}"
# shellcheck source=scripts/_venv.sh
. "$REPO/scripts/_venv.sh"
# The resolver's last-resort ambient-python fallback is only safe with this
# check -- see sdv_preflight in scripts/_venv.sh.
sdv_preflight sportsdataverse.scrape.stats curl_cffi
SEASONS="${1:-1996:2025}"
MAX_RESTARTS="${MAX_RESTARTS:-6}"
WD="$REPO/logs/watchdog_$(date -u +%Y%m%d_%H%M%S).log"

log() { echo "[$(date -u '+%F %T')Z] $*" | tee -a "$WD"; }

log "supervisor start: seasons=$SEASONS max_restarts=$MAX_RESTARTS"
n=0
while :; do
  RUN="$REPO/logs/supervised_sweep_$(date -u +%Y%m%d_%H%M%S).log"
  log "launch #$((n + 1)) -> $RUN"
  ( cd "$REPO" && . "$HOME/.config/sdv/env" 2>/dev/null; \
    SCRAPE_WORKERS="${SCRAPE_WORKERS:-6}" \
      bash scripts/run_pipeline.sh -m backfill -k 10,11,12 -s "$SEASONS" >> "$RUN" 2>&1 )
  rc=$?
  if [ "$rc" -eq 0 ]; then
    log "SWEEP COMPLETE (rc=$rc) — supervisor exiting"
    break
  fi
  n=$((n + 1))
  if [ "$n" -ge "$MAX_RESTARTS" ]; then
    log "GIVING UP after $n restarts (last rc=$rc) — needs investigation"
    break
  fi
  back=$((30 * n))
  log "sweep died rc=$rc without completing — restart $n/$MAX_RESTARTS after ${back}s backoff"
  sleep "$back"
done
log "supervisor exit"
