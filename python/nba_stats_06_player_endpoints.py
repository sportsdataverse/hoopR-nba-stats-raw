#!/usr/bin/env python
"""Stage 06 -- one payload per player: ``playerawards`` and ``commonplayerinfo``.

Both endpoints take a player id, so the season and game stages never reach them.
The players come from the newest ``commonallplayers`` capture on disk (stage 01),
which lists everyone who has ever been on a roster.

``LO:HI`` (END years, like every stage) picks the players whose careers touch
those seasons. ``1947:2027`` is everybody (about 5,200 players, two requests
each); one current season is about 530 players.

    python python/nba_stats_06_player_endpoints.py --check 1947:2027
    python python/nba_stats_06_player_endpoints.py 1947:2027
    python python/nba_stats_06_player_endpoints.py --refresh 2027
    python python/nba_stats_06_player_endpoints.py --endpoints=playerawards 2027

Files are ``{endpoint}/players/{player_id}.json``. The ``players`` level is needed:
15 players have ids that read as a year (Dedric Willoughby is 2000), and
``{endpoint}/2000.json`` is where a season capture goes, so the commit and bundle
scripts would file those players under a season.

Resumable: a file on disk is skipped. ``--refresh`` asks again, because awards,
teams and career years change; an answer that fails its check never replaces the
file. A player with no awards is a real answer (an empty table) and is kept.

Run by hand, in no pipeline mode, and never on a datacenter IP without the proxy
pool: stats.nba.com hangs there. Commit with:

    git add nba_stats/json/playerawards/players nba_stats/json/commonplayerinfo/players
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nba_stats_raw_scrape._capture_runtime import (  # noqa: E402
    LEAGUE_ID,
    STATS_PREFIX,
    WORKERS,
    Progress,
    _log,
    load_stats_module,
    no_proxy_error,
    open_transport,
    parse_common,
    resolve_store,
    start_heartbeat,
    summarize_health,
)
from nba_stats_raw_scrape.season_capture import write_payload  # noqa: E402

#: Endpoint -> the arguments it takes besides the player id.
PLAYER_ENDPOINTS: dict[str, dict[str, str]] = {
    "commonplayerinfo": {"league_id": LEAGUE_ID},
    "playerawards": {},
}


def player_path(store: str | Path, endpoint: str, player_id: int) -> Path:
    """Where one player's payload lives in the raw store."""
    return Path(store) / endpoint / "players" / f"{player_id}.json"


def players_for_seasons(store: str | Path, seasons: list[int]) -> list[int]:
    """Ids of the players whose careers touch ``seasons`` (END years), sorted.

    Read from the newest ``commonallplayers`` capture. Its ``FROM_YEAR`` /
    ``TO_YEAR`` are START years, so each is compared as year + 1.
    """
    captures = [p for p in Path(store, "commonallplayers").glob("*.json") if p.stem.isdigit()]
    if not captures:
        raise FileNotFoundError(f"no commonallplayers capture under {store}; run stage 01 first")
    newest = max(captures, key=lambda p: int(p.stem))
    table = json.loads(newest.read_text(encoding="utf-8"))["resultSets"][0]
    who, first, last = (table["headers"].index(c) for c in ("PERSON_ID", "FROM_YEAR", "TO_YEAR"))
    return sorted(
        int(row[who])
        for row in table["rowSet"]
        if any(int(row[first]) + 1 <= season <= int(row[last]) + 1 for season in seasons)
    )


def payload_problem(endpoint: str, player_id: int, payload: object) -> str | None:
    """Why ``payload`` must not be saved for this player, or ``None`` if it is good.

    Presence on disk is the resume key, so a wrong answer saved once is never
    asked for again.
    """
    if not isinstance(payload, dict) or payload.get("resource") != endpoint:
        return "not this endpoint's payload"
    # One endpoint echoes its parameters as a dict, the other as a list of dicts. An
    # empty awards table has no row to check, so the echo is what names the player.
    echoed = payload.get("parameters") or {}
    for part in echoed if isinstance(echoed, list) else [echoed]:
        if "PlayerID" in part and int(part["PlayerID"]) != player_id:
            return "an answer about another player"
    tables = payload.get("resultSets") or []
    if not tables or not tables[0].get("headers"):
        return "no result table"
    rows = tables[0].get("rowSet") or []
    if not rows and endpoint == "commonplayerinfo":
        return "no row for the player"
    at = tables[0]["headers"].index("PERSON_ID")
    if any(int(row[at]) != player_id for row in rows):
        return "rows of another player"
    return None


def capture_player(
    stats, transport, store, endpoint: str, player_id: int, *, refresh: bool = False
) -> str:
    """Capture one endpoint for one player: ``"written"``, ``"present"`` or ``"failed"``."""
    path = player_path(store, endpoint, player_id)
    if path.exists() and not refresh:
        return "present"
    try:
        payload = getattr(stats, f"{STATS_PREFIX}_{endpoint}")(
            player_id=str(player_id),
            return_parsed=False,
            transport=transport,
            **PLAYER_ENDPOINTS[endpoint],
        )
        problem = payload_problem(endpoint, player_id, payload)
    except Exception as exc:  # noqa: BLE001 - one player must not stop the sweep
        # The type only: an exception's text can carry the proxy URL.
        problem = type(exc).__name__
    if problem:
        _log(f"{endpoint} {player_id}: not saved ({problem})")
        return "failed"
    write_payload(path, payload)
    return "written"


def main(argv: list[str]) -> int:
    parsed = parse_common(argv, __doc__)
    if parsed is None:
        return 2
    seasons, targeted, check_only = parsed
    if targeted:
        _log("stage 06: --game-ids names games; the player pass has no per-game scope")
        return 0
    refresh = "--refresh" in argv
    named = next((a.split("=", 1)[1] for a in argv if a.startswith("--endpoints=")), None)
    endpoints = (
        list(PLAYER_ENDPOINTS)
        if named is None
        else [e.strip() for e in named.split(",") if e.strip()]
    )
    unknown = sorted(set(endpoints) - set(PLAYER_ENDPOINTS))
    if unknown:
        _log(f"stage 06: --endpoints names no player endpoint: {', '.join(unknown)}")
        return 2

    store = resolve_store()
    players = players_for_seasons(store, seasons)
    todo = [
        (e, p)
        for p in players
        for e in endpoints
        if refresh or not player_path(store, e, p).exists()
    ]
    present = len(players) * len(endpoints) - len(todo)
    _log(f"stage 06 store: {store}")
    _log(
        f"{len(players)} players x {len(endpoints)} endpoints | {present} on disk"
        f" | {len(todo)} to fetch | workers={WORKERS}"
    )

    transport, health, pool = open_transport()
    if not pool:
        return no_proxy_error()
    _log(f"proxy pool: {len(pool)} entries")
    if check_only:
        _log("--check: stage sized and proxy pool verified; fetching nothing")
        return 0

    stats, _games, _seasons = load_stats_module()
    progress = Progress()
    _hb, stop_hb = start_heartbeat(progress, health, len(pool))
    progress.begin_season(seasons[-1], len(todo))
    done = {"written": 0, "present": present, "failed": 0}
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futures = [
            ex.submit(capture_player, stats, transport, store, e, p, refresh=refresh)
            for e, p in todo
        ]
        for future in as_completed(futures):
            done[future.result()] += 1
            progress.tick()
    stop_hb.set()
    summarize_health(health)
    _log(
        f"stage 06 complete: {done['written']} written, {done['present']} already present,"
        f" {done['failed']} failed"
    )
    # A run that saved nothing it was asked for is a failure, not a quiet success.
    return 1 if todo and not done["written"] else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
