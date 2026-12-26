"""Stage 07: which G League games are asked for, what may be saved, and where.

The payloads are real answers (``fixtures/gleague/README.md``); the network is
replaced by a function that hands them back.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures" / "gleague"
GAME = "2022500137"

sys.path.insert(0, str(REPO / "python"))
_spec = importlib.util.spec_from_file_location(
    "nba_stats_07_gleague", REPO / "python" / "nba_stats_07_gleague.py"
)
stage = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(stage)

from nba_stats_raw_scrape import _capture_runtime as rt  # noqa: E402


def _sample(endpoint: str) -> dict:
    return json.loads((FIXTURES / f"{endpoint}.json").read_text(encoding="utf-8"))


def _schedule_ids(schedule: dict) -> list[str]:
    return [g["gameId"] for d in schedule["leagueSchedule"]["gameDates"] for g in d["games"]]


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setenv("STATS_RATE_HITS", "0")
    monkeypatch.setenv("STATS_RATE_WINDOW", "0")


def _get(calls: list, answers: dict | None = None):
    """Answers any game with the real sample, its game id set to the one asked for."""

    def get(endpoint, params):
        calls.append((endpoint, params))
        answer = copy.deepcopy((answers or {}).get(endpoint, _sample(endpoint)))
        if isinstance(answer, Exception):
            raise answer
        if "GameID" in params:
            text = json.dumps(answer).replace(GAME, params["GameID"])
            answer = json.loads(text)
        return answer

    return get


@pytest.fixture
def run(tmp_path, monkeypatch):
    """Run the stage for real, with the store in tmp_path and no network."""
    from sportsdataverse.nba import nba_stats_runtime

    health = SimpleNamespace()
    monkeypatch.setenv(stage.STORE_ENV, str(tmp_path))
    monkeypatch.setattr(stage, "open_transport", lambda: ("T", health, ["p"]))
    monkeypatch.setattr(stage, "summarize_health", lambda health: None)
    monkeypatch.setattr(
        stage, "start_heartbeat", lambda *a: (None, SimpleNamespace(set=lambda: None))
    )

    def _run(argv, calls, answers=None):
        get = _get(calls, answers)

        def fake(endpoint, params, *, transport):
            assert transport == "T"
            return get(endpoint, params)

        monkeypatch.setattr(nba_stats_runtime, "_get", fake)
        return stage.main(argv)

    return _run


def test_season_names_cross_a_century():
    assert [stage.season_name(y) for y in (2000, 2010, 2026)] == ["1999-00", "2009-10", "2025-26"]


def test_cup_games_are_taken_and_preseason_is_not():
    schedule = _sample("scheduleleaguev2")
    kinds = {i[:3] for i in _schedule_ids(schedule)}
    assert kinds == {"201", "205"}
    assert {i[:3] for i in stage.finished_games(schedule)} == {"205"}


def test_an_unfinished_game_is_not_asked_for():
    schedule = _sample("scheduleleaguev2")
    game = next(
        g
        for d in schedule["leagueSchedule"]["gameDates"]
        for g in d["games"]
        if g["gameId"].startswith("205")
    )
    before = stage.finished_games(schedule)
    game["gameStatus"] = 1
    assert set(before) - set(stage.finished_games(schedule)) == {game["gameId"]}


@pytest.mark.parametrize("endpoint", sorted(stage.GAME_ENDPOINTS))
def test_a_real_game_answer_is_good_and_another_games_is_not(endpoint):
    assert stage.game_problem(endpoint, GAME, _sample(endpoint)) is None
    assert stage.game_problem(endpoint, "2022500138", _sample(endpoint)) == (
        "an answer about another game"
    )


def test_answers_without_data_are_empty():
    plays = _sample("playbyplayv3")
    plays["game"]["actions"] = []
    rotation = _sample("gamerotation")
    rotation["resultSets"][1]["rowSet"] = []  # one side is enough: half a rotation is no lineup
    box = _sample("boxscoretraditionalv3")
    box["boxScoreTraditional"]["awayTeam"]["players"] = []
    summary = _sample("boxscoresummaryv3")
    summary["boxScoreSummary"]["period"] = 0
    for endpoint, payload in {
        "playbyplayv3": plays,
        "gamerotation": rotation,
        "boxscoretraditionalv3": box,
        "boxscoresummaryv3": summary,
    }.items():
        assert stage.game_problem(endpoint, GAME, payload) == "empty"


def test_a_summary_without_inactive_players_is_good():
    summary = _sample("boxscoresummaryv3")
    for side in ("homeTeam", "awayTeam"):
        summary["boxScoreSummary"][side]["inactives"] = []
    assert stage.game_problem("boxscoresummaryv3", GAME, summary) is None


@pytest.mark.parametrize("endpoint", sorted(stage.SEASON_ENDPOINTS))
def test_a_season_answer_must_be_about_that_season(endpoint):
    assert stage.season_problem(endpoint, 2024, _sample(endpoint)) is None
    assert stage.season_problem(endpoint, 2023, _sample(endpoint)) == (
        "an answer about another season"
    )


def test_a_run_saves_everything_and_the_next_one_asks_nothing(run, tmp_path):
    calls: list = []
    games = stage.finished_games(_sample("scheduleleaguev2"))
    assert run(["2024"], calls) == 0
    saved = {str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*.json")}
    assert saved == {"scheduleleaguev2/2024.json", "playerindex/2024.json"} | {
        f"{e}/2024/{g}.json" for e in stage.GAME_ENDPOINTS for g in games
    }
    assert len(calls) == 2 + 4 * len(games)
    asked = dict(calls)
    assert asked["scheduleleaguev2"] == {"LeagueID": "20", "Season": "2023-24"}
    assert asked["gamerotation"]["LeagueID"] == "20"
    assert run(["2024"], calls) == 0
    assert len(calls) == 2 + 4 * len(games)


def test_a_missing_rotation_is_asked_for_again_and_is_not_a_failure(run, tmp_path):
    empty = _sample("gamerotation")
    for table in empty["resultSets"]:
        table["rowSet"] = []
    games = stage.finished_games(_sample("scheduleleaguev2"))
    assert run(["2024"], [], {"gamerotation": empty}) == 0
    assert not (tmp_path / "gamerotation").exists()
    calls: list = []
    assert run(["2024"], calls) == 0
    assert [c[0] for c in calls] == ["gamerotation"] * len(games)


def test_a_season_still_being_played_asks_for_its_schedule_again(run):
    live = _sample("scheduleleaguev2")
    live["leagueSchedule"]["gameDates"][-1]["games"][-1]["gameStatus"] = 1
    assert run(["2024"], [], {"scheduleleaguev2": live}) == 0
    calls: list = []
    assert run(["2024"], calls) == 0
    assert [c[0] for c in calls].count("scheduleleaguev2") == 1


def test_check_asks_nothing(run, capsys):
    calls: list = []
    assert run(["--check", "2010:2024"], calls) == 0
    assert not calls
    assert "season 2010: no schedule on disk yet" in capsys.readouterr().out


def test_seasons_run_newest_first(run):
    calls: list = []
    run(["2023:2024"], calls)
    asked = [p["Season"] for e, p in calls if e == "scheduleleaguev2"]
    assert asked == ["2023-24", "2022-23"]


def test_a_blocked_site_stops_the_run_and_the_error_text_is_not_logged(run, monkeypatch, capsys):
    monkeypatch.setattr(stage, "MAX_FAILURES_IN_A_ROW", 5)
    monkeypatch.setattr(stage, "WORKERS", 1)
    refused = dict.fromkeys(stage.GAME_ENDPOINTS, TimeoutError("http://user:secret@proxy"))
    run(["2024"], [], refused)  # leaves the season files on disk, so only games are asked for
    calls: list = []
    assert run(["2010:2024"], calls, refused) == 1
    assert len(calls) == 5
    out = capsys.readouterr().out
    assert "TimeoutError" in out
    assert "secret" not in out


def test_the_pace_is_shared_by_all_threads(monkeypatch):
    monkeypatch.setenv("STATS_RATE_HITS", "1")
    monkeypatch.setenv("STATS_RATE_WINDOW", "0.1")
    rt._last_call = 0.0
    started = time.monotonic()
    threads = [threading.Thread(target=rt.pace) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert time.monotonic() - started >= 0.39


def test_no_proxies_stop_the_run(run, monkeypatch):
    monkeypatch.setattr(stage, "open_transport", lambda: (None, None, []))
    calls: list = []
    assert run(["2024"], calls) == 1
    assert not calls
