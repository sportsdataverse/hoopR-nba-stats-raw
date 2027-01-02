#!/usr/bin/env python
"""Save the official transaction logs of the NBA, the G League and the WNBA.

The leagues' own sites draw their transactions pages from one JSON file each: signings, waivers and
trades for all three, and for the G League also assignments, recalls, call-ups and two-way signings.
Akamai refuses datacenter IPs, so each request takes the next proxy of the stats pool.

Layout, the rows as served, one row per line::

    {store}/player_movement/{season}/{nba|gleague|wnba}.json

- **Season:** the END year, turning over on July 1 when the league year does, for the NBA (from
  2015-07-01) and the G League (from 2021-08-03); the calendar year for the WNBA.
- **The feed rules inside its own dates, and older stored rows stay.** The WNBA's file holds the
  current season only (on 2027-01-01 it started at 2026-04-03), so its history exists only here.
- An answer with under half of the rows stored for its dates is refused.
- Exit 1 when a league failed; the others are still saved.

    python python/nba_stats_09_player_movement.py

Runs from ``scripts/daily_transactions.sh`` all year: the pipeline's daily mode rests in August and
September, when teams sign their training-camp players, and the WNBA's rests in its free agency.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nba_stats_05_game_reports import _log  # noqa: E402
from nba_stats_08_official_nba import _no_credentials  # noqa: E402
from nba_stats_raw_scrape._capture_runtime import resolve_store  # noqa: E402

ENDPOINT = "player_movement"
PROXY_TRIES = 4
URLS = {
    "nba": "https://stats.nba.com/js/data/playermovement/NBA_Player_Movement.json",
    "gleague": "https://cdn-gleague.nba.com/static/json/staticData/GLeagueTransactions.json",
    "wnba": "https://cdn.wnba.com/static/json/staticData/WNBATransactions.json",
}


def _day(row: dict) -> dt.date:
    return dt.date.fromisoformat(row["TRANSACTION_DATE"][:10])


def season_of(league: str, day: dt.date) -> int:
    return day.year + (league != "wnba" and day.month >= 7)


def rows_of(payload) -> list[dict]:
    """The rows of either shape: a bare list, or the NBA's ``{"NBA_Player_Movement": {"rows"}}``."""
    rows = payload["NBA_Player_Movement"]["rows"] if isinstance(payload, dict) else payload
    if not rows:
        raise ValueError("no transaction rows")
    return rows


def save(league: str, rows: list[dict], store: Path) -> dict[str, int]:
    """Merge one answer into the season files; returns what was served, kept and written."""
    paths = sorted((store / ENDPOINT).glob(f"*/{league}.json"))
    stored = [r for p in paths for r in json.loads(p.read_text(encoding="utf-8"))]
    first = min(map(_day, rows))
    older = [r for r in stored if _day(r) < first]
    if 2 * len(rows) < len(stored) - len(older):
        raise ValueError(
            f"{len(rows)} rows served, {len(stored) - len(older)} stored since {first}"
        )
    seasons: dict[int, list[dict]] = defaultdict(list)
    for row in rows + older:
        seasons[season_of(league, _day(row))].append(row)
    written = 0
    for season, part in seasons.items():
        # A total order, so a feed that only reshuffles its rows changes nothing.
        lines = [
            (r["TRANSACTION_DATE"], json.dumps(r, separators=(",", ":"), ensure_ascii=False))
            for r in part
        ]
        body = "[\n" + ",\n".join(line for _, line in sorted(lines)) + "\n]\n"
        path = store / ENDPOINT / str(season) / f"{league}.json"
        if path.exists() and path.read_text(encoding="utf-8") == body:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(body, encoding="utf-8")
        os.replace(tmp, path)
        written += 1
    return {"served": len(rows), "older": len(older), "files_written": written}


def capture(store: Path, get: Callable[[str], object]) -> int:
    """Save every league; returns how many failed."""
    failed = 0
    for league, url in URLS.items():
        for attempt in range(1, PROXY_TRIES + 1):
            try:
                _log(f"{league}: {save(league, rows_of(get(url)), store)}")
                break
            except Exception as exc:  # noqa: BLE001 - any bad answer is asked again on another proxy
                _log(f"{league} attempt {attempt}: {type(exc).__name__} {_no_credentials(exc)}")
        else:
            failed += 1
    return failed


def main() -> int:
    from curl_cffi import requests
    from sportsdataverse.scrape.stats.proxy import RoundRobin, load_proxies

    pool = RoundRobin(load_proxies())  # empty pool -> next() is None -> direct

    def get(url: str):
        proxy = pool.next()
        answer = requests.get(
            url,
            impersonate="chrome",
            timeout=60,
            proxies={"http": proxy, "https": proxy} if proxy else None,
        )
        answer.raise_for_status()
        return answer.json()

    return 1 if capture(Path(resolve_store()), get) else 0


if __name__ == "__main__":
    raise SystemExit(main())
