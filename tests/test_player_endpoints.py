"""Stage 06: who is asked for, what may be saved, and where it lands.

The payloads are real answers (``fixtures/player_endpoints/README.md``); the
network is replaced by a stats module that hands them back.
"""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures" / "player_endpoints"
LEBRON = 2544

sys.path.insert(0, str(REPO / "python"))
_spec = importlib.util.spec_from_file_location(
    "nba_stats_06_player_endpoints", REPO / "python" / "nba_stats_06_player_endpoints.py"
)
stage = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(stage)


def _sample(endpoint: str) -> dict:
    return json.loads((FIXTURES / f"{endpoint}.json").read_text(encoding="utf-8"))


@pytest.fixture
def store(tmp_path: Path) -> Path:
    (tmp_path / "commonallplayers").mkdir()
    shutil.copy(FIXTURES / "commonallplayers.json", tmp_path / "commonallplayers" / "2027.json")
    return tmp_path


def _stats(calls: list, answers: dict | None = None):
    """A stand-in stats module answering with the real samples (or ``answers``)."""
    answers = answers or {}

    def _wrapper(endpoint):
        def fn(**kwargs):
            calls.append((endpoint, kwargs))
            answer = answers.get(endpoint, _sample(endpoint))
            if isinstance(answer, Exception):
                raise answer
            return answer

        return fn

    return SimpleNamespace(**{f"nba_stats_{e}": _wrapper(e) for e in stage.PLAYER_ENDPOINTS})


def _names(store: Path, seasons: list[int]) -> set[str]:
    table = _sample("commonallplayers")["resultSets"][0]
    name = {row[0]: row[2] for row in table["rowSet"]}
    return {name[i] for i in stage.players_for_seasons(store, seasons)}


def test_players_are_chosen_by_end_year(store):
    # Willoughby played only in 1999-2000, stored as FROM_YEAR = TO_YEAR = 1999.
    assert "Dedric Willoughby" in _names(store, [2000])
    assert "Dedric Willoughby" not in _names(store, [1999])
    assert "Dedric Willoughby" not in _names(store, [2001])


def test_a_long_career_counts_for_a_season_in_its_middle(store):
    assert "LeBron James" in _names(store, [2015])
    assert "LeBron James" not in _names(store, [2003])


def test_the_whole_range_is_every_listed_player(store):
    listed = _sample("commonallplayers")["resultSets"][0]["rowSet"]
    assert len(stage.players_for_seasons(store, list(range(1947, 2028)))) == len(listed)


def test_the_newest_player_list_wins(store):
    old = _sample("commonallplayers")
    old["resultSets"][0]["rowSet"] = []
    (store / "commonallplayers" / "2026.json").write_text(json.dumps(old), encoding="utf-8")
    assert stage.players_for_seasons(store, [2027])


def test_no_player_list_is_an_error_not_an_empty_run(tmp_path):
    with pytest.raises(FileNotFoundError, match="stage 01"):
        stage.players_for_seasons(tmp_path, [2027])


@pytest.mark.parametrize("endpoint", sorted(stage.PLAYER_ENDPOINTS))
def test_a_real_answer_is_saved_whole_and_then_skipped(store, endpoint):
    calls: list = []
    stats = _stats(calls)
    assert stage.capture_player(stats, "T", store, endpoint, LEBRON) == "written"
    saved = store / endpoint / "players" / "2544.json"
    assert json.loads(saved.read_text(encoding="utf-8")) == _sample(endpoint)
    assert stage.capture_player(stats, "T", store, endpoint, LEBRON) == "present"
    assert [c[0] for c in calls] == [endpoint]
    assert calls[0][1]["transport"] == "T"
    assert calls[0][1]["return_parsed"] is False
    assert calls[0][1]["player_id"] == "2544"


def test_refresh_asks_again_and_a_bad_answer_keeps_the_file(store):
    calls: list = []
    stage.capture_player(_stats(calls), "T", store, "playerawards", LEBRON)
    saved = store / "playerawards" / "players" / "2544.json"
    before = saved.read_bytes()
    bad = _stats(calls, {"playerawards": {}})
    assert stage.capture_player(bad, "T", store, "playerawards", LEBRON, refresh=True) == "failed"
    assert len(calls) == 2
    assert saved.read_bytes() == before


def test_a_player_without_awards_is_a_real_answer(store):
    empty = _sample("playerawards")
    empty["resultSets"][0]["rowSet"] = []
    stats = _stats([], {"playerawards": empty})
    assert stage.capture_player(stats, "T", store, "playerawards", LEBRON) == "written"


def test_player_info_without_a_row_is_not_saved(store):
    empty = _sample("commonplayerinfo")
    empty["resultSets"][0]["rowSet"] = []
    stats = _stats([], {"commonplayerinfo": empty})
    assert stage.capture_player(stats, "T", store, "commonplayerinfo", LEBRON) == "failed"
    assert not (store / "commonplayerinfo").exists()


@pytest.mark.parametrize("endpoint", sorted(stage.PLAYER_ENDPOINTS))
def test_another_players_answer_is_not_saved(endpoint):
    payload = _sample(endpoint)
    assert stage.payload_problem(endpoint, LEBRON, payload) is None
    assert stage.payload_problem(endpoint, 2000, payload) == "an answer about another player"
    del payload["parameters"]
    assert stage.payload_problem(endpoint, 2000, payload) == "rows of another player"


def test_an_empty_awards_table_must_still_name_the_player():
    empty = _sample("playerawards")
    empty["resultSets"][0]["rowSet"] = []
    assert stage.payload_problem("playerawards", 2000, empty) == "an answer about another player"


def test_a_failed_fetch_is_counted_and_its_text_is_not_logged(store, capsys):
    stats = _stats([], {"playerawards": ConnectionError("http://user:secret@proxy:1")})
    assert stage.capture_player(stats, "T", store, "playerawards", LEBRON) == "failed"
    out = capsys.readouterr().out
    assert "ConnectionError" in out
    assert "secret" not in out


def test_a_player_id_that_reads_as_a_year_is_not_a_season_capture(store):
    """``ops/commit_raw_json.sh`` treats every four-digit name at depth 2 as a season."""
    path = stage.player_path(store, "playerawards", 2000)
    second_level = path.relative_to(store).parts[1]
    assert not re.fullmatch(r"[0-9]{4}(\.json)?", second_level)


class _Pool:
    """What ``open_transport`` returns, without a network."""

    def __init__(self, monkeypatch, store, stats, pool=("p",)):
        health = SimpleNamespace(endpoint_summary=lambda: [], close=lambda: None)
        monkeypatch.setattr(stage, "resolve_store", lambda: str(store))
        monkeypatch.setattr(stage, "open_transport", lambda: ("T", health, list(pool)))
        monkeypatch.setattr(stage, "load_stats_module", lambda: (stats, [], []))
        monkeypatch.setattr(stage, "summarize_health", lambda health: None)
        monkeypatch.setattr(
            stage, "start_heartbeat", lambda *a: (None, SimpleNamespace(set=lambda: None))
        )


def test_check_fetches_nothing(store, monkeypatch, capsys):
    calls: list = []
    _Pool(monkeypatch, store, _stats(calls))
    assert stage.main(["--check", "2020"]) == 0
    assert not calls
    assert "1 players x 2 endpoints | 0 on disk | 2 to fetch" in capsys.readouterr().out


def test_a_run_writes_both_endpoints_then_has_nothing_to_do(store, monkeypatch):
    calls: list = []
    _Pool(monkeypatch, store, _stats(calls))
    assert stage.main(["2020"]) == 0
    assert {c[0] for c in calls} == set(stage.PLAYER_ENDPOINTS)
    assert stage.main(["2020"]) == 0
    assert len(calls) == 2
    assert stage.main(["--refresh", "--endpoints=playerawards", "2020"]) == 0
    assert [c[0] for c in calls[2:]] == ["playerawards"]


def test_a_run_that_saves_nothing_fails(store, monkeypatch):
    broken = {e: ConnectionError("down") for e in stage.PLAYER_ENDPOINTS}
    _Pool(monkeypatch, store, _stats([], broken))
    assert stage.main(["2020"]) == 1


def test_no_proxies_and_a_wrong_endpoint_stop_the_run(store, monkeypatch):
    calls: list = []
    _Pool(monkeypatch, store, _stats(calls), pool=())
    assert stage.main(["2020"]) != 0
    assert stage.main(["--endpoints=playerprofilev2", "2020"]) == 2
    assert not calls


def test_the_wrappers_take_the_arguments_the_stage_sends():
    import inspect

    from sportsdataverse.nba import nba_stats

    for endpoint, extra in stage.PLAYER_ENDPOINTS.items():
        params = inspect.signature(getattr(nba_stats, f"nba_stats_{endpoint}")).parameters
        assert {"player_id", "return_parsed", *extra} <= set(params)
