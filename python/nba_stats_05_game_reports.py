#!/usr/bin/env python
"""Capture nba.com's Inside the Game "blueprint" game reports, one JSON per game.

Source: ``https://www.nba.com/inside-the-game/blueprint/{game_id}``, a server-rendered page whose
report sdv-py's ``nba_game_report(game_id, raw=True)`` returns as a dict. **www.nba.com only: this
stage never calls stats.nba.com.** The game ids come from the published schedule master
(hoopR-nba-stats-data ``nba_stats/nba_stats_schedule_master.parquet``): the season's finished
games (``game_status`` 3), preseason included. Reports start with 2026-27 (END year 2027).

Layout: ``{store}/blueprint/{END_YEAR}/{game_id}.json``, the bare report dict.

- Resumable: a game already on disk is skipped, so a daily run fetches only new games.
- A page with no report yet (``{}``) is not stored, so a later run asks again. A stored report
  that lacks a published module (shot difficulty, a spotlight, the defining moments), or lists one
  in its ``missingModules``, is fetched again while its game is under ``REFETCH_DAYS`` days old.
- Exit 1 when a fetch failed, or when ten or more games were asked and none had a report: the page
  or its report path has likely moved, and a run that stores nothing must not read as success.
- Sequential, at most one request per ``GAME_REPORT_DELAY`` seconds (default 2), start to start.
- Stops after ``GAME_REPORT_MAX_ERRORS`` consecutive failed fetches (default 5): an Akamai block
  answers every request the same way, and hammering it does not help.

    python python/nba_stats_05_game_reports.py              # the current season
    python python/nba_stats_05_game_reports.py 2027 --check # count what is left, no request

Env: ``GAME_REPORT_SCHEDULE`` (path or URL of the schedule master, default the published one),
``GAME_REPORT_DELAY``, ``GAME_REPORT_MAX_ERRORS``; the per-request timeout and retries are sdv-py's
``SDV_PY_NBA_STATS_TIMEOUT`` / ``SDV_PY_NBA_STATS_RETRIES``. The store root follows
``resolve_store()``. Exit 0 when every fetch answered (a game without a report counts as answered),
1 when any fetch failed.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import os
import sys
import time
import urllib.request
from pathlib import Path
from typing import Callable

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nba_stats_raw_scrape._capture_runtime import resolve_store  # noqa: E402

SCHEDULE_URL = (
    "https://raw.githubusercontent.com/sportsdataverse/hoopR-nba-stats-data/main/"
    "nba_stats/nba_stats_schedule_master.parquet"
)
ENDPOINT = "blueprint"
#: Modules hoopR-nba-stats-data publishes (game_report_shots / _spotlights / _moments).
PUBLISHED_MODULES = frozenset(
    {
        "shot_difficulty",
        "gravity_spotlight",
        "leverage_spotlight",
        "defensive_spotlight",
        "defining_moments",
    }
)
REFETCH_DAYS = 3


def current_season(today: dt.date) -> int:
    """END-year season: October rolls to the next year."""
    return today.year + 1 if today.month >= 10 else today.year


def read_schedule(src: str) -> pl.DataFrame:
    """The schedule master from a path or URL (fetched as bytes: polars' own HTTP reader is not used)."""
    if src.startswith(("http://", "https://")):
        with urllib.request.urlopen(src, timeout=60) as resp:  # noqa: S310 -- fixed https source
            return pl.read_parquet(io.BytesIO(resp.read()))
    return pl.read_parquet(src)


def finished_game_ids(schedule: pl.DataFrame, season: int) -> list[str]:
    """The season's finished games (``game_status`` 3), 10-character ids, in schedule order."""
    done = schedule.filter((pl.col("season") == season) & (pl.col("game_status") == 3))
    return done["game_id"].cast(pl.Utf8).str.zfill(10).unique(maintain_order=True).to_list()


def recent_game_ids(
    schedule: pl.DataFrame, season: int, today: dt.date, days: int = REFETCH_DAYS
) -> set[str]:
    """The season's games dated within ``days`` of ``today`` (``game_date_est``, ET)."""
    since = (today - dt.timedelta(days=days)).isoformat()
    recent = schedule.filter(
        (pl.col("season") == season) & (pl.col("game_date_est").str.slice(0, 10) >= since)
    )
    return set(recent["game_id"].cast(pl.Utf8).str.zfill(10).to_list())


def _incomplete(path: Path) -> bool:
    """A stored report missing a published module, or listing one as not built yet."""
    report = json.loads(path.read_text(encoding="utf-8"))
    missing = set(report.get("missingModules") or []) | (PUBLISHED_MODULES - report.keys())
    return bool(PUBLISHED_MODULES & missing)


def _write_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)


def _log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def capture(
    game_ids: list[str],
    store: Path,
    season: int,
    *,
    fetch: Callable[[str], dict],
    delay: float,
    max_errors: int,
    recent: frozenset[str] | set[str] = frozenset(),
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, int]:
    """Fetch and store every game not on disk yet; returns counts."""
    from sportsdataverse.errors import AssetFetchError, NoDataError

    out = store / ENDPOINT / str(season)
    todo = [
        g
        for g in game_ids
        if not (out / f"{g}.json").exists() or (g in recent and _incomplete(out / f"{g}.json"))
    ]
    counts = {
        "games": len(game_ids),
        "todo": len(todo),
        "kept": 0,
        "empty": 0,
        "missing": 0,
        "failed": 0,
    }
    streak = 0
    last = None
    for i, gid in enumerate(todo, 1):
        if last is not None:
            sleep(max(0.0, delay - (clock() - last)))
        last = clock()
        try:
            report = fetch(gid)
        except NoDataError:  # HTTP 404: no page for this id
            counts["missing"] += 1
            streak = 0
            continue
        except ValueError as exc:  # HTTP 400/422 or a malformed id: this game only
            counts["failed"] += 1
            _log(f"{gid} failed: {exc}")
            continue
        except AssetFetchError as exc:  # transport error, 403/5xx, or a page without __NEXT_DATA__
            counts["failed"] += 1
            streak += 1
            _log(f"{gid} failed: {exc}")
            if streak >= max_errors:
                _log(f"stopping: {streak} fetches failed in a row")
                break
            continue
        streak = 0
        if report:
            _write_atomic(out / f"{gid}.json", report)
            counts["kept"] += 1
        else:
            counts["empty"] += 1
        if i % 25 == 0:
            _log(f"{i}/{len(todo)} {counts}")
    return counts


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    season = int(args[0]) if args else current_season(dt.date.today())
    src = os.environ.get("GAME_REPORT_SCHEDULE", SCHEDULE_URL)
    schedule = read_schedule(src)
    ids = finished_game_ids(schedule, season)
    store = Path(resolve_store())
    if "--check" in argv:
        have = sum((store / ENDPOINT / str(season) / f"{g}.json").exists() for g in ids)
        _log(
            f"[check] season {season}: {len(ids)} finished games, {have} captured, {len(ids) - have} to fetch"
        )
        return 0

    from sportsdataverse.nba.nba_inside_the_game import nba_game_report

    _log(f"start: season {season}, {len(ids)} finished games, store {store}")
    counts = capture(
        ids,
        store,
        season,
        fetch=lambda gid: nba_game_report(gid, raw=True),
        delay=float(os.environ.get("GAME_REPORT_DELAY", "2")),
        max_errors=int(os.environ.get("GAME_REPORT_MAX_ERRORS", "5")),
        recent=recent_game_ids(schedule, season, dt.date.today()),
    )
    _log(f"done: season {season} {counts}")
    if counts["todo"] >= 10 and not counts["kept"] and not counts["failed"]:
        _log("no report in any answer: has the page or its report path moved?")
        return 1
    return 1 if counts["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
