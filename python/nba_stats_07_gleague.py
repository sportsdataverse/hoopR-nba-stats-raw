#!/usr/bin/env python
"""Stage 07 -- G League games: plays, rotations, box score and summary, one file each.

The G League is league 20 on the same stats.nba.com host. Its files go to their
own store, ``nbagl_stats/json``, laid out like the NBA one:

    scheduleleaguev2/{season}.json    playerindex/{season}.json
    {endpoint}/{season}/{game_id}.json    for the four GAME_ENDPOINTS

``season`` is the END year (2026 = 2025-26). Seasons run newest first.

    python python/nba_stats_07_gleague.py --check 2010:2026
    timeout 280m python python/nba_stats_07_gleague.py 2010:2026

The game list is the schedule's finished games, never ``leaguegamelog``, which
leaves out the cup (ids starting 205). Preseason and all-star games are left
out. A schedule that still lists unfinished games is asked for again each run.

Measured with a 93-request probe on 2026-12-26: all four files are there for
every game checked from 2009-10 (season 2010) on. 2005-06 has rotations and box
scores but no plays, and the seasons between were not checked.

Resumable: a file on disk is skipped, and an answer without data is counted and
never saved, so it is asked for again next time. A game with no rotation is
normal in the G League.

Pace: one request a second in total, whatever the number of workers. Change it
with STATS_RATE_HITS / STATS_RATE_WINDOW. The run gives up after
MAX_FAILURES_IN_A_ROW failed requests. Run by hand, in no pipeline mode, and
never on a datacenter IP without the proxy pool: stats.nba.com hangs there.

``nbagl_stats/`` is gitignored: publishing these files is a separate decision.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nba_stats_raw_scrape._capture_runtime import (  # noqa: E402
    REPO,
    WORKERS,
    Progress,
    _log,
    no_proxy_error,
    open_transport,
    pace,
    parse_common,
    start_heartbeat,
    summarize_health,
)
from nba_stats_raw_scrape.season_capture import write_payload  # noqa: E402

GLEAGUE_ID = "20"
STORE_ENV = "SDV_PY_NBAGL_RAW_JSON_DIR"
MAX_FAILURES_IN_A_ROW = 60

#: Season endpoint -> what it takes besides the league and the season.
SEASON_ENDPOINTS: dict[str, dict[str, str]] = {
    "scheduleleaguev2": {},
    "playerindex": {"Active": "0", "AllStar": "0", "Historical": "0", "TeamID": "0"},
}
#: Game endpoint -> what it takes besides the game id.
GAME_ENDPOINTS: dict[str, dict[str, str]] = {
    "playbyplayv3": {"EndPeriod": "0", "StartPeriod": "0"},
    "gamerotation": {"LeagueID": GLEAGUE_ID},
    "boxscoretraditionalv3": {
        "EndPeriod": "14",
        "EndRange": "0",
        "RangeType": "0",
        "StartPeriod": "0",
        "StartRange": "0",
    },
    "boxscoresummaryv3": {},
}
NOT_CAPTURED = ("201", "203")  # preseason, all-star


def season_name(season: int) -> str:
    """The site's name for an END-year season: 2010 -> ``2009-10``."""
    return f"{season - 1}-{season % 100:02d}"


def season_path(store: Path, endpoint: str, season: int) -> Path:
    return store / endpoint / f"{season}.json"


def game_path(store: Path, endpoint: str, season: int, game_id: str) -> Path:
    return store / endpoint / str(season) / f"{game_id}.json"


def _scheduled(schedule: dict) -> list[dict]:
    dates = (schedule.get("leagueSchedule") or {}).get("gameDates") or []
    games = [game for date in dates for game in date.get("games") or []]
    return [g for g in games if not str(g["gameId"]).startswith(NOT_CAPTURED)]


def finished_games(schedule: dict) -> list[str]:
    """Ids of the finished games to capture, in id order."""
    return sorted({str(g["gameId"]) for g in _scheduled(schedule) if g.get("gameStatus") == 3})


def read_schedule(store: Path, season: int) -> dict | None:
    path = season_path(store, "scheduleleaguev2", season)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def season_problem(endpoint: str, season: int, payload: dict) -> str | None:
    """Why a season answer must not be saved, or ``None`` if it is good."""
    if endpoint == "scheduleleaguev2":
        ids = [str(g["gameId"]) for g in _scheduled(payload)]
        if not ids:
            return "empty"
        # A game id is league (20), kind (one digit), START year (two), number.
        ours = any(i[:2] == GLEAGUE_ID and i[3:5] == f"{(season - 1) % 100:02d}" for i in ids)
    else:
        if not (payload.get("resultSets") or [{}])[0].get("rowSet"):
            return "empty"
        echoed = payload.get("parameters") or {}
        ours = (echoed.get("LeagueID"), echoed.get("Season")) == (GLEAGUE_ID, season_name(season))
    return None if ours else "an answer about another season"


def game_problem(endpoint: str, game_id: str, payload: dict) -> str | None:
    """Why a game answer must not be saved, or ``None`` if it is good.

    The NBA stages' ``is_v3_game_shell`` does not fit here: it reads a summary
    without inactive players as unfinished, and many G League games have none (9 of 21 probed).
    """
    if endpoint == "gamerotation":
        answered = (payload.get("parameters") or {}).get("GameID")
        tables = payload.get("resultSets") or []
        has_data = bool(tables) and all(t.get("rowSet") for t in tables)
    else:
        key = {
            "playbyplayv3": "game",
            "boxscoretraditionalv3": "boxScoreTraditional",
            "boxscoresummaryv3": "boxScoreSummary",
        }[endpoint]
        body = payload.get(key) or {}
        answered = body.get("gameId")
        if endpoint == "playbyplayv3":
            has_data = bool(body.get("actions"))
        elif endpoint == "boxscoretraditionalv3":
            has_data = all((body.get(s) or {}).get("players") for s in ("homeTeam", "awayTeam"))
        else:
            has_data = bool(body.get("period"))
    if not has_data:
        return "empty"
    return None if answered == game_id else "an answer about another game"


class Capture:
    """Ask, check and save. Stops asking after MAX_FAILURES_IN_A_ROW failures."""

    def __init__(self, get) -> None:
        self.get, self.lock, self.failures = get, threading.Lock(), 0

    @property
    def stopped(self) -> bool:
        return self.failures >= MAX_FAILURES_IN_A_ROW

    def save(self, endpoint: str, params: dict, path: Path, problem_of) -> str:
        """``"written"``, ``"empty"`` (no data at the source), ``"failed"`` or ``"not asked"``."""
        if self.stopped:
            return "not asked"
        pace()
        try:
            payload = self.get(endpoint, params)
            problem = problem_of(payload) if payload else "no answer"
        except Exception as exc:  # noqa: BLE001 - one request must not stop the sweep
            # The type only: an exception's text can carry the proxy URL.
            problem = type(exc).__name__
        with self.lock:
            self.failures = 0 if problem in (None, "empty") else self.failures + 1
        if problem:
            _log(f"{endpoint} {path.stem}: not saved ({problem})")
            return "empty" if problem == "empty" else "failed"
        write_payload(path, payload)
        return "written"

    def season(self, store: Path, endpoint: str, season: int) -> str:
        params = {
            "LeagueID": GLEAGUE_ID,
            "Season": season_name(season),
            **SEASON_ENDPOINTS[endpoint],
        }
        path = season_path(store, endpoint, season)
        return self.save(endpoint, params, path, lambda p: season_problem(endpoint, season, p))

    def game(self, store: Path, endpoint: str, season: int, game_id: str) -> str:
        params = {"GameID": game_id, **GAME_ENDPOINTS[endpoint]}
        path = game_path(store, endpoint, season, game_id)
        return self.save(endpoint, params, path, lambda p: game_problem(endpoint, game_id, p))


def missing_files(store: Path, season: int, schedule: dict) -> list[tuple[str, str]]:
    return [
        (endpoint, game_id)
        for game_id in finished_games(schedule)
        for endpoint in GAME_ENDPOINTS
        if not game_path(store, endpoint, season, game_id).exists()
    ]


def report(store: Path, season: int) -> None:
    """One line on what is on disk for a season."""
    schedule = read_schedule(store, season)
    if schedule is None:
        _log(f"season {season}: no schedule on disk yet")
        return
    missing = Counter(endpoint for endpoint, _ in missing_files(store, season, schedule))
    gaps = ", ".join(f"{e} {missing[e]}" for e in GAME_ENDPOINTS if missing[e]) or "none"
    _log(f"season {season}: {len(finished_games(schedule))} finished games | missing: {gaps}")


def main(argv: list[str]) -> int:
    parsed = parse_common(argv, __doc__)
    if parsed is None:
        return 2
    seasons, targeted, check_only = parsed
    if targeted:
        _log("stage 07: --game-ids reads NBA ids; name the seasons instead")
        return 2
    seasons = sorted(seasons, reverse=True)
    store = Path(os.environ.get(STORE_ENV) or REPO / "nbagl_stats" / "json")
    os.environ.setdefault("STATS_RATE_HITS", "1")
    os.environ.setdefault("STATS_RATE_WINDOW", "1")
    _log(f"stage 07 store: {store} | {len(seasons)} seasons | workers={WORKERS}")

    transport, health, pool = open_transport()
    if not pool:
        return no_proxy_error()
    _log(f"proxy pool: {len(pool)} entries")
    if check_only:
        for season in seasons:
            report(store, season)
        _log("--check: stage sized and proxy pool verified; fetching nothing")
        return 0

    from sportsdataverse.nba.nba_stats_runtime import _get

    capture = Capture(lambda endpoint, params: _get(endpoint, params, transport=transport))
    progress = Progress()
    _hb, stop_hb = start_heartbeat(progress, health, len(pool))
    done: Counter[str] = Counter()
    for season in seasons:
        schedule = read_schedule(store, season)
        if schedule is None or any(g.get("gameStatus") != 3 for g in _scheduled(schedule)):
            done[capture.season(store, "scheduleleaguev2", season)] += 1
            schedule = read_schedule(store, season)
        if not season_path(store, "playerindex", season).exists():
            done[capture.season(store, "playerindex", season)] += 1
        if schedule is None:
            continue  # counted and logged above
        todo = missing_files(store, season, schedule)
        progress.begin_season(season, len(todo))

        def _one(job: tuple[str, str], season: int = season) -> str:
            outcome = capture.game(store, job[0], season, job[1])
            progress.tick()
            return outcome

        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            done.update(ex.map(_one, todo))
        report(store, season)
        if capture.stopped:
            break
    stop_hb.set()
    summarize_health(health)
    _log(
        "stage 07 complete: " + (", ".join(f"{n} {k}" for k, n in done.items()) or "nothing to do")
    )
    if capture.stopped:
        _log(
            f"ERROR: stopped after {MAX_FAILURES_IN_A_ROW} failed requests in a row; run it again later"
        )
        return 1
    # A run that asked and saved nothing is a failure, not a quiet success.
    return 1 if done["failed"] and not done["written"] else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
