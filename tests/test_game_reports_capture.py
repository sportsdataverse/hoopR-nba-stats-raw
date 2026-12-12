"""Offline tests for the blueprint game-report stage (python/nba_stats_05_game_reports.py).

``fetch`` is injected, so nothing here touches www.nba.com. The two fixtures are real reports
captured 2026-12-12: 0012600002 (preseason, no gravity or defensive spotlight) and 0022600300.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
from pathlib import Path

import polars as pl
import pytest
from sportsdataverse.errors import AssetFetchError, NoDataError
from sportsdataverse.nba.nba_inside_the_game import parse_nba_game_report

_SPEC = importlib.util.spec_from_file_location(
    "gr", Path(__file__).resolve().parent.parent / "python" / "nba_stats_05_game_reports.py"
)
gr = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(gr)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "blueprint"
REPORTS = {
    p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(FIXTURES.glob("*.json"))
}


def _schedule() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "game_id": ["0012600002", "0022600300", "0022600300", "0022600999", "0022500001"],
            "season": [2027, 2027, 2027, 2027, 2026],
            "game_status": [3, 3, 3, 1, 3],
        }  # fmt: skip
    )


def _run(store: Path, ids: list[str], fetch, **kw) -> dict[str, int]:
    kw = {"delay": 0.0, "max_errors": 5, "sleep": lambda s: None, **kw}
    return gr.capture(ids, store, 2027, fetch=fetch, **kw)


def test_finished_game_ids_keeps_the_seasons_final_games_once() -> None:
    assert gr.finished_game_ids(_schedule(), 2027) == ["0012600002", "0022600300"]


def test_current_season_rolls_in_october() -> None:
    assert gr.current_season(dt.date(2026, 9, 30)) == 2026
    assert gr.current_season(dt.date(2026, 10, 1)) == 2027
    assert gr.current_season(dt.date(2027, 6, 15)) == 2027


def test_capture_stores_each_report_and_the_stored_file_parses(tmp_path: Path) -> None:
    counts = _run(tmp_path, list(REPORTS), REPORTS.__getitem__)
    assert counts == {"games": 2, "todo": 2, "kept": 2, "empty": 0, "missing": 0, "failed": 0}
    for gid in REPORTS:
        stored = json.loads(
            (tmp_path / "blueprint" / "2027" / f"{gid}.json").read_text(encoding="utf-8")
        )
        assert stored == REPORTS[gid]
        frames = parse_nba_game_report(stored)
        assert frames["shots"].height > 100 and frames["moments"].height == 5
        assert frames["shots"]["game_id"].unique().to_list() == [gid]


def test_capture_skips_games_on_disk(tmp_path: Path) -> None:
    _run(tmp_path, list(REPORTS), REPORTS.__getitem__)
    asked: list[str] = []
    counts = _run(tmp_path, list(REPORTS), lambda g: asked.append(g) or REPORTS[g])
    assert asked == [] and counts["todo"] == 0


def test_an_empty_report_is_not_stored_so_the_next_run_asks_again(tmp_path: Path) -> None:
    counts = _run(tmp_path, ["0022600301"], lambda g: {})
    assert counts["empty"] == 1 and not (tmp_path / "blueprint").exists()


def test_a_404_is_missing_and_the_run_goes_on(tmp_path: Path) -> None:
    def fetch(gid: str) -> dict:
        if gid == "0012600002":
            raise NoDataError("404")
        return REPORTS[gid]

    counts = _run(tmp_path, list(REPORTS), fetch)
    assert counts["missing"] == 1 and counts["kept"] == 1 and counts["failed"] == 0


def test_consecutive_failures_stop_the_run(tmp_path: Path) -> None:
    asked: list[str] = []

    def blocked(gid: str) -> dict:
        asked.append(gid)
        raise AssetFetchError("HTTP 403")

    ids = [f"00226{i:05d}" for i in range(10)]
    counts = _run(tmp_path, ids, blocked, max_errors=3)
    assert len(asked) == 3 and counts["failed"] == 3


def test_requests_are_paced_start_to_start(tmp_path: Path) -> None:
    now = [0.0]
    slept: list[float] = []

    def fetch(gid: str) -> dict:
        now[0] += 0.5  # each fetch takes half a second
        return REPORTS[gid]

    _run(tmp_path, list(REPORTS), fetch, delay=2.0, clock=lambda: now[0], sleep=slept.append)
    assert slept == [pytest.approx(1.5)]  # one gap, topped up to 2 s


def test_a_bad_request_fails_that_game_only(tmp_path: Path) -> None:
    def fetch(gid: str) -> dict:
        if gid == "0012600002":
            raise ValueError("HTTP 400")
        return REPORTS[gid]

    counts = _run(tmp_path, list(REPORTS), fetch, max_errors=1)
    assert counts["failed"] == 1 and counts["kept"] == 1


def test_a_success_resets_the_failure_streak(tmp_path: Path) -> None:
    ids = ["0022600001", "0022600300", "0022600002", "0022600003"]

    def fetch(gid: str) -> dict:
        if gid in REPORTS:
            return REPORTS[gid]
        raise AssetFetchError("HTTP 503")

    counts = _run(tmp_path, ids, fetch, max_errors=2)
    assert counts["failed"] == 3 and counts["kept"] == 1  # 1 fail, reset, then 2 fails stop it


def test_a_recent_report_missing_a_published_module_is_fetched_again(tmp_path: Path) -> None:
    gid = "0022600300"
    partial = {**REPORTS[gid], "missingModules": ["shot_difficulty"]}
    _run(tmp_path, [gid], lambda g: partial)
    asked: list[str] = []
    _run(tmp_path, [gid], lambda g: asked.append(g) or REPORTS[g], recent={gid})
    assert asked == [gid]
    stored = json.loads(
        (tmp_path / "blueprint" / "2027" / f"{gid}.json").read_text(encoding="utf-8")
    )
    assert stored["missingModules"] == []
    # an older game, or one missing only an unpublished module, is left alone
    _run(tmp_path, [gid], lambda g: partial, recent=set())
    assert (tmp_path / "blueprint" / "2027" / f"{gid}.json").read_text(
        encoding="utf-8"
    ) == json.dumps(REPORTS[gid], separators=(",", ":"))


def test_recent_game_ids_by_eastern_date() -> None:
    sched = pl.DataFrame(
        {
            "game_id": ["0022600300", "0022600400", "0022500001"],
            "season": [2027, 2027, 2026],
            "game_date_est": [
                "2026-12-01T00:00:00Z",
                "2026-12-10T00:00:00Z",
                "2026-12-10T00:00:00Z",
            ],
        }
    )
    assert gr.recent_game_ids(sched, 2027, dt.date(2026, 12, 12)) == {"0022600400"}


def test_a_recent_report_lacking_a_published_module_is_fetched_again(tmp_path: Path) -> None:
    gid = "0012600002"  # the real preseason report: no gravity or defensive spotlight at all
    _run(tmp_path, [gid], REPORTS.__getitem__)
    asked: list[str] = []
    _run(tmp_path, [gid], lambda g: asked.append(g) or REPORTS[g], recent={gid})
    assert asked == [gid]


def test_a_report_missing_only_an_unpublished_module_is_left_alone(tmp_path: Path) -> None:
    gid = "0022600300"
    _run(tmp_path, [gid], lambda g: {**REPORTS[g], "missingModules": ["team_top_sets"]})
    asked: list[str] = []
    _run(tmp_path, [gid], lambda g: asked.append(g) or REPORTS[g], recent={gid})
    assert asked == []
