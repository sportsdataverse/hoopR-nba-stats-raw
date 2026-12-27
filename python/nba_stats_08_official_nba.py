#!/usr/bin/env python
"""Capture official.nba.com: Last Two Minute reports and referee assignments.

Source: **official.nba.com only, never stats.nba.com.** The fetch, its error classes and the
payload checks live in sdv-py (``sportsdataverse.nba.nba_officiating``); this stage decides what
to ask for and what to keep. Akamai refuses some datacenter IPs, so every request takes the next
proxy of the stats pool when ``PROXY_*`` is set, and goes direct without it.

Layout, one file per game or date, in the END-year season folder::

    {store}/official_nba_l2m/{END}/{game_id}.json                    the report as served (2018-19 on)
    {store}/official_nba_referee_assignments/{END}/{YYYY-MM-DD}.json  all three leagues (2015-12-02 on)

- **Reports:** the season's list page names every game with a report. A listed game not on disk is
  fetched; one played in the last ``RECHECK_DAYS`` days is fetched again, because a report can
  change after it is posted (2026-27: 132 of 140 were last changed the day after the game, 7 two
  days after, 1 six days after). ``--probe`` also asks for the games of the stored assignments
  that are not on the page. The 2018-19 page leaves many out (9 of 45 unlisted games tried had a
  report) and 2019-20 to 2021-22 list 1 to 6 fewer than atlhawksfanatic/L2M holds. Of 129
  unlisted games tried in January 2022 and December 2026 none had one. A game without a report is
  asked again on every ``--probe`` run.
- **Assignments:** one request per finished day (US Eastern). A day not on disk is fetched and the
  last ``RECHECK_DAYS`` days are fetched again. The payload holds the NBA, the G League and the
  WNBA. A day without games (4 of the 86 from 2026-10-01 to 2026-12-25) is not stored, so it is
  asked again.
- A file is rewritten only when its content changed, and never by an answer that lost more than
  half of a league's games or of the graded calls: the stored one stays and the log says so.
- The first days of October also run the season just ended, whose last days they still cover.
- Exit 1 when a fetch failed (a day the feed does not answer counts), when no report is listed
  from November of the season on, or when a week between November and April has no crew: the page
  or feed has likely moved. Each half stops after ``OFFICIAL_NBA_MAX_ERRORS`` failures in a row
  (default 5).

    python python/nba_stats_08_official_nba.py                    # the current season
    python python/nba_stats_08_official_nba.py 2016:2026          # history
    python python/nba_stats_08_official_nba.py 2019:2022 --probe  # then the unlisted reports
    python python/nba_stats_08_official_nba.py --check 2016:2026  # count what is stored, no request

Env: ``OFFICIAL_NBA_DELAY`` seconds between request starts (default 2), ``OFFICIAL_NBA_MAX_ERRORS``,
and sdv-py's ``SDV_PY_HTTP_TIMEOUT`` / ``SDV_PY_HTTP_RETRIES``. The store root follows
``resolve_store()``.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import time
from collections.abc import Callable, Iterable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nba_stats_04_injury_report import _now_et, end_year  # noqa: E402
from nba_stats_05_game_reports import _log, _write_atomic  # noqa: E402
from nba_stats_raw_scrape._capture_runtime import resolve_store  # noqa: E402

L2M = "official_nba_l2m"
ASSIGNMENTS = "official_nba_referee_assignments"
L2M_FIRST_SEASON = 2019  # the JSON reports start on 2019-01-01; earlier ones are PDFs
ASSIGNMENTS_FIRST_DAY = dt.date(2015, 12, 2)
RECHECK_DAYS = 7
PROXY_TRIES = 3


def season_days(season: int, today: dt.date) -> list[dt.date]:
    """The season folder's finished days with a feed, oldest first."""
    day = max(dt.date(season - 1, 10, 1), ASSIGNMENTS_FIRST_DAY)
    last = min(dt.date(season, 10, 31), today - dt.timedelta(days=1))
    days = [day + dt.timedelta(days=i) for i in range((last - day).days + 1)]
    return [d for d in days if end_year(d) == season]


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _report_day(path: Path) -> dt.date:
    """The day a stored report's game was played; one without a readable date is always recent."""
    try:
        return dt.date.fromisoformat(str(_load(path)["game"][0].get("GameDate"))[:10])
    except ValueError:
        return dt.date.max


def _calls(report: dict) -> dict[str, int]:
    return {"calls": len(report.get("l2m") or [])}


def _games(assignments: dict) -> dict[str, int]:
    return {league: len(block["Table"]["rows"]) for league, block in assignments.items()}


def assigned_game_ids(folder: Path) -> list[str]:
    """The NBA games of a season's stored assignments, preseason left out (it has no reports)."""
    ids = [
        str(row["game_id"]).zfill(10)
        for path in sorted(folder.glob("*.json"))
        for row in _load(path)["nba"]["Table"]["rows"]
    ]
    return [g for g in dict.fromkeys(ids) if not g.startswith("001")]


class Pacer:
    """At most one request start per ``delay`` seconds, over everything the run asks for."""

    def __init__(self, delay: float) -> None:
        self.delay, self.last = delay, None

    def __call__(self) -> None:
        if self.last is not None:
            time.sleep(max(0.0, self.delay - (time.monotonic() - self.last)))
        self.last = time.monotonic()


def through_pool(call: Callable, pool, pace: Callable[[], None]) -> Callable:
    """``call(x, proxy=...)`` on the next proxy, trying others when a fetch fails; direct if none."""
    from sportsdataverse.errors import AssetFetchError

    def fetch(x):
        for attempt in range(1, PROXY_TRIES + 1):
            url = pool.next()
            pace()
            try:
                return call(x, proxy={"http": url, "https": url} if url else None)
            except AssetFetchError:
                if url is None or attempt == PROXY_TRIES:
                    raise

    return fetch


def capture(
    keys: Iterable[str],
    folder: Path,
    *,
    fetch: Callable[[str], dict],
    rows: Callable[[dict], dict[str, int]],
    max_errors: int,
    always_answers: bool = False,
) -> dict[str, int]:
    """Fetch every key into ``folder/{key}.json``, writing only new or changed content.

    ``rows`` counts the rows of each part of a payload. No row at all is not stored, and an answer
    with under half of a stored part's rows does not replace it (``kept``). With
    ``always_answers`` a key without an answer is a failure, not a normal miss.
    """
    from sportsdataverse.errors import AssetFetchError, NoDataError

    counts = dict.fromkeys(
        ("asked", "new", "changed", "same", "kept", "empty", "missing", "failed"), 0
    )
    streak = 0
    for key in keys:
        path = folder / f"{key}.json"
        if counts["asked"] and counts["asked"] % 50 == 0:
            _log(f"{folder.parent.name}/{folder.name} {counts}")
        counts["asked"] += 1
        try:
            payload = fetch(key)
        except (NoDataError, AssetFetchError, ValueError) as exc:
            if isinstance(exc, NoDataError) and not always_answers:
                counts["missing"] += 1  # nothing published under this key
                streak = 0
                continue
            # blocked, down, or not what was asked for
            counts["failed"] += 1
            streak += 1
            _log(f"{folder.parent.name} {key} failed: {_no_credentials(exc)}")
            if streak >= max_errors:
                _log(f"stopping: {streak} fetches failed in a row")
                break
            continue
        streak = 0
        stored = _load(path) if path.exists() else None
        have, got = rows(stored) if stored is not None else {}, rows(payload)
        if any(2 * got.get(part, 0) < n for part, n in have.items()):
            _log(f"{folder.parent.name} {key}: kept the stored file ({have}), not {got}")
            counts["kept"] += 1
        elif not any(got.values()):
            counts["empty"] += 1
        elif stored == payload:
            counts["same"] += 1
        else:
            _write_atomic(path, payload)
            counts["new" if stored is None else "changed"] += 1
    return counts


def _no_credentials(exc: Exception) -> str:
    return re.sub(r"//[^/@\s]+@", "//", str(exc))


def capture_assignments(season: int, store: Path, today: dt.date, *, fetch, max_errors) -> dict:
    folder = store / ASSIGNMENTS / str(season)
    recent = today - dt.timedelta(days=RECHECK_DAYS)
    finished = season_days(season, today)
    days = [d.isoformat() for d in finished if d >= recent or not (folder / f"{d}.json").exists()]
    counts = capture(
        days, folder, fetch=fetch, rows=_games, max_errors=max_errors, always_answers=True
    )
    # From November to April some league plays every week.
    week = [folder / f"{d}.json" for d in finished if d >= recent]
    in_season = end_year(today) == season and today.month in (11, 12, 1, 2, 3, 4)
    if in_season and not any(p.exists() for p in week):
        _log(f"season {season}: a week without a crew. Has the feed moved?")
        counts["failed"] += 1
    return counts


def capture_reports(
    season: int, store: Path, today: dt.date, *, listed, fetch, max_errors, probe=False
) -> dict:
    """``listed(season)`` gives the ids on the season's page (``NoDataError``: no page yet)."""
    from sportsdataverse.errors import AssetFetchError, NoDataError

    folder = store / L2M / str(season)
    try:
        ids = listed(season)
    except NoDataError:
        ids = []
    except (AssetFetchError, ValueError) as exc:
        _log(f"season {season}: the list of reports failed: {_no_credentials(exc)}")
        return {"failed": 1}
    if not ids and today >= dt.date(season - 1, 11, 1):
        _log(f"season {season}: no report listed. Has the page moved?")
        return {"failed": 1}
    if probe:
        ids = list(dict.fromkeys(ids + assigned_game_ids(store / ASSIGNMENTS / str(season))))
    recent = today - dt.timedelta(days=RECHECK_DAYS)
    todo = [
        g
        for g in ids
        if not (folder / f"{g}.json").exists() or _report_day(folder / f"{g}.json") >= recent
    ]
    counts = capture(todo, folder, fetch=fetch, rows=_calls, max_errors=max_errors)
    return {"listed": len(ids), **counts}


def _seasons(spec: str | None, today: dt.date) -> list[int]:
    current = end_year(today)
    lo, _, hi = (spec or str(current)).partition(":")
    seasons = list(range(int(lo), int(hi or lo) + 1))
    # The season folder turns over on October 1, when September 30 is still to be asked for.
    ended = end_year(today - dt.timedelta(days=RECHECK_DAYS + 1))
    if current in seasons and ended not in seasons:
        seasons.insert(0, ended)
    return seasons


def _check(seasons: list[int], store: Path, today: dt.date) -> int:
    for season in seasons:
        days = season_days(season, today)
        have = sum((store / ASSIGNMENTS / str(season) / f"{d}.json").exists() for d in days)
        reports = len(list((store / L2M / str(season)).glob("*.json")))
        _log(
            f"[check] season {season}: {have} of {len(days)} days stored, {reports} reports stored"
        )
    return 0


def main(argv: list[str]) -> int:
    from sportsdataverse.nba.nba_officiating import (
        nba_l2m,
        nba_l2m_games,
        nba_referee_assignments,
    )
    from sportsdataverse.scrape.stats.proxy import RoundRobin, load_proxies

    args = [a for a in argv[1:] if not a.startswith("--")]
    today = _now_et().date()
    seasons = _seasons(args[0] if args else None, today)
    store = Path(resolve_store())
    if "--check" in argv:
        return _check(seasons, store, today)

    pool = RoundRobin(load_proxies())  # empty pool -> next() is None -> direct
    pace = Pacer(float(os.environ.get("OFFICIAL_NBA_DELAY", "2")))
    max_errors = int(os.environ.get("OFFICIAL_NBA_MAX_ERRORS", "5"))
    failed = 0
    for season in seasons:
        counts = capture_assignments(
            season,
            store,
            today,
            fetch=through_pool(
                lambda d, proxy: nba_referee_assignments(d, raw=True, proxy=proxy), pool, pace
            ),
            max_errors=max_errors,
        )
        failed += counts["failed"]
        _log(f"season {season} referee assignments: {counts}")
        if season < L2M_FIRST_SEASON:
            continue
        counts = capture_reports(
            season,
            store,
            today,
            listed=through_pool(
                lambda s, proxy: nba_l2m_games(s, proxy=proxy)["game_id"].to_list(), pool, pace
            ),
            fetch=through_pool(lambda g, proxy: nba_l2m(g, raw=True, proxy=proxy), pool, pace),
            max_errors=max_errors,
            probe="--probe" in argv,
        )
        failed += counts["failed"]
        _log(f"season {season} last two minute reports: {counts}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
