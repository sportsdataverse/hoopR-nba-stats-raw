"""Offline tests for the official.nba.com stage (python/nba_stats_08_official_nba.py).

sdv-py's ``download`` is replaced by a stand-in that serves the real captures in
``tests/fixtures/official_nba``, so its status and payload checks run for real.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
from pathlib import Path

import nba_stats_08_official_nba as stage
import pytest
from sportsdataverse.errors import AssetFetchError, NoDataError
from sportsdataverse.nba import nba_officiating

REPO = Path(__file__).resolve().parent.parent
FIX = REPO / "tests" / "fixtures" / "official_nba"
FINALS_G5 = "0042500405"  # played 2026-06-13
OCTOBER = "0022600009"  # played 2026-10-23


def _json(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


REPORT = _json(f"l2m_json_{FINALS_G5}.json")
GAMES = _json("referee_assignments_2026-06-13.json")
NO_GAMES = _json("referee_assignments_2026-12-24.json")


class _Response:
    def __init__(self, status: int, body: str) -> None:
        self.status_code, self.text, self.content = status, body, body.encode()
        self.headers: dict[str, str] = {}

    def json(self):
        return json.loads(self.text)


class _Site:
    """official.nba.com as captured; ``blocked`` answers Akamai's refusal to matching URLs."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.proxies: list = []
        self.blocked = lambda url: False
        self.edit = lambda text: text

    def __call__(self, url: str, params=None, proxy=None, **_) -> _Response:
        key = params["date"] if params else url.rstrip("/").rsplit("/", 1)[-1]
        self.asked.append(key)
        self.proxies.append(proxy)
        if self.blocked(key):
            return _Response(403, "<HTML><TITLE>Access Denied</TITLE></HTML>")
        if params:
            path = FIX / f"referee_assignments_{key}.json"
            path = path if path.exists() else FIX / "referee_assignments_2026-12-24.json"
        elif key.endswith(".json"):
            path = FIX / f"l2m_json_{key}"
        else:
            path = FIX / f"l2m_listing_{key[:7]}.html"
        if not path.exists():
            return _Response(403, (FIX / "l2m_json_0022500002_no_report_s3_403.xml").read_text())
        return _Response(200, self.edit(path.read_text(encoding="utf-8")))


@pytest.fixture
def site(monkeypatch, tmp_path) -> _Site:
    fake = _Site()
    monkeypatch.setattr(nba_officiating, "download", fake)
    monkeypatch.setenv("SDV_PY_NBA_RAW_JSON_DIR", str(tmp_path))
    monkeypatch.setenv("OFFICIAL_NBA_DELAY", "0")
    for name in ("PROXY_ENDPOINT", "PROXY_KEY", "PROXY_PKG", "OFFICIAL_NBA_MAX_ERRORS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(stage, "_now_et", lambda: dt.datetime(2026, 12, 26, 8, 0))
    return fake


def _run(*args: str) -> int:
    return stage.main(["stage", *args])


def _stored(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


def test_a_season_is_stored_one_file_per_report_and_day_with_games(site, tmp_path) -> None:
    assert _run("2027") == 0
    # one folder level above the season, which is all ops/commit_raw_json.sh stages
    report, day = _stored(tmp_path)
    assert report == f"official_nba_l2m/2027/{OCTOBER}.json"
    assert day == "official_nba_referee_assignments/2027/2026-12-25.json"
    assert json.loads((tmp_path / report).read_text()) == _json(f"l2m_json_{OCTOBER}.json")
    assert json.loads((tmp_path / day).read_text()) == _json("referee_assignments_2026-12-25.json")
    days = [k for k in site.asked if k[:2] == "20" and len(k) == 10]
    assert (days[0], days[-1], len(days)) == ("2026-10-01", "2026-12-25", 86)  # never today
    assert sum(k.endswith(".json") for k in site.asked) == 140  # every listed report


def test_a_second_run_asks_only_for_what_is_missing_or_recent(site, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(stage, "_now_et", lambda: dt.datetime(2026, 6, 16, 8, 0))
    folder = tmp_path / stage.ASSIGNMENTS / "2026"
    folder.mkdir(parents=True)
    for i in range(300):  # every day but the last few and one older gap
        day = (dt.date(2025, 10, 1) + dt.timedelta(days=i)).isoformat()
        if day < "2026-06-13" and day != "2026-01-05":
            (folder / f"{day}.json").write_text(json.dumps(GAMES))
    before = (folder / "2026-06-08.json").read_bytes()
    counts = stage.capture_assignments(
        2026,
        tmp_path,
        dt.date(2026, 6, 16),
        fetch=lambda d: nba_officiating.nba_referee_assignments(d, raw=True),
        max_errors=5,
    )
    assert site.asked == ["2026-01-05"] + [f"2026-06-{d:02d}" for d in range(9, 16)]
    # 9 to 12 June are stored and the feed now says "no games": the stored crews stay
    assert counts == {
        "asked": 8, "new": 1, "changed": 0, "same": 0, "kept": 4, "empty": 3, "missing": 0,
        "failed": 0,
    }  # fmt: skip
    assert json.loads((folder / "2026-06-13.json").read_text()) == GAMES
    assert (folder / "2026-06-09.json").read_bytes() == before


@pytest.mark.parametrize(
    ("today", "asked"), [(dt.date(2026, 6, 20), True), (dt.date(2026, 6, 21), False)]
)
def test_a_stored_report_is_checked_again_for_seven_days(site, tmp_path, today, asked) -> None:
    path = tmp_path / stage.L2M / "2026" / f"{FINALS_G5}.json"
    older = json.loads(json.dumps(REPORT))
    older["l2m"][0]["CallRatingName"] = "CNC"
    stage._write_atomic(path, older)
    counts = stage.capture_reports(
        2026,
        tmp_path,
        today,
        listed=lambda season: [FINALS_G5],
        fetch=lambda g: nba_officiating.nba_l2m(g, raw=True),
        max_errors=5,
    )
    assert (counts["asked"], counts.get("changed")) == ((1, 1) if asked else (0, 0))
    assert json.loads(path.read_text()) == (REPORT if asked else older)


def test_an_unchanged_answer_leaves_the_file_alone(site, tmp_path) -> None:
    folder = tmp_path / "x" / "2026"
    keep = dict(fetch=lambda k: REPORT, rows=stage._calls, max_errors=5)
    assert stage.capture(["a"], folder, **keep)["new"] == 1
    os.utime(folder / "a.json", (1, 1))
    assert stage.capture(["a"], folder, **keep)["same"] == 1
    assert (folder / "a.json").stat().st_mtime == 1


def _day(nba_games: int) -> dict:
    """The feed's first day (9 NBA games) cut to ``nba_games``."""
    day = _json("referee_assignments_2015-12-02.json")
    del day["nba"]["Table"]["rows"][nba_games:]
    return day


@pytest.mark.parametrize(("games", "outcome"), [(1, "kept"), (4, "kept"), (5, "changed")])
def test_an_answer_with_under_half_the_games_does_not_replace_the_day(
    tmp_path, games, outcome
) -> None:
    folder = tmp_path / stage.ASSIGNMENTS / "2016"
    stage._write_atomic(folder / "a.json", _day(9))
    counts = stage.capture(
        ["a"], folder, fetch=lambda d: _day(games), rows=stage._games, max_errors=5
    )
    assert counts[outcome] == 1
    left = json.loads((folder / "a.json").read_text())
    assert stage._games(left)["nba"] == (9 if outcome == "kept" else games)


def test_an_answer_that_lost_a_league_does_not_replace_the_stored_day(tmp_path, capsys) -> None:
    folder = tmp_path / stage.ASSIGNMENTS / "2026"
    stage._write_atomic(folder / "2026-06-13.json", GAMES)
    without_nba = {**GAMES, "nba": NO_GAMES["nba"]}  # the WNBA games are still there
    counts = stage.capture(
        ["2026-06-13"], folder, fetch=lambda d: without_nba, rows=stage._games, max_errors=5
    )
    assert counts["kept"] == 1 and json.loads((folder / "2026-06-13.json").read_text()) == GAMES
    assert "kept the stored file" in capsys.readouterr().out


def test_a_stored_report_without_a_date_is_asked_again(site, tmp_path) -> None:
    undated = json.loads(json.dumps(REPORT))
    undated["game"][0]["GameDate"] = None
    stage._write_atomic(tmp_path / stage.L2M / "2026" / f"{FINALS_G5}.json", undated)
    counts = stage.capture_reports(
        2026, tmp_path, dt.date(2026, 9, 1), listed=lambda s: [FINALS_G5],
        fetch=lambda g: nba_officiating.nba_l2m(g, raw=True), max_errors=5,
    )  # fmt: skip
    assert counts["changed"] == 1


@pytest.mark.parametrize(
    ("today", "answer", "failed"),
    [
        (dt.date(2026, 11, 1), NO_GAMES, 1),  # from November to April a week without one crew
        (dt.date(2027, 2, 20), NO_GAMES, 1),
        (dt.date(2027, 4, 30), NO_GAMES, 1),
        (dt.date(2026, 10, 31), NO_GAMES, 0),
        (dt.date(2027, 7, 25), NO_GAMES, 0),  # the Olympic break of 2024 was such a week
        (dt.date(2026, 10, 9), None, 5),  # the feed itself is gone: stopped after five
    ],
)
def test_a_dead_feed_fails_the_run(tmp_path, today, answer, failed) -> None:
    def fetch(day):
        if answer is None:
            raise NoDataError("404")
        return answer

    counts = stage.capture_assignments(2027, tmp_path, today, fetch=fetch, max_errors=5)
    assert counts["failed"] == failed


@pytest.mark.parametrize(
    ("spec", "today", "seasons"),
    [
        (None, dt.date(2026, 9, 30), [2026]),
        (None, dt.date(2026, 10, 1), [2026, 2027]),  # September 30 is still to be asked for
        ("2027", dt.date(2026, 10, 8), [2026, 2027]),  # what run_pipeline.sh passes
        ("2027", dt.date(2026, 10, 9), [2027]),
        ("2016:2018", dt.date(2026, 10, 1), [2016, 2017, 2018]),
    ],
)
def test_the_season_just_ended_is_finished_in_october(spec, today, seasons) -> None:
    assert stage._seasons(spec, today) == seasons


def test_a_report_without_graded_calls_is_not_stored(tmp_path) -> None:
    folder = tmp_path / "x" / "2026"
    counts = stage.capture(
        ["a"],
        folder,
        fetch=lambda k: {**REPORT, "l2m": []},
        rows=stage._calls,
        max_errors=5,
    )
    assert counts["empty"] == 1 and not folder.exists()


def test_a_block_stops_each_half_and_fails_the_run(site, tmp_path, capsys) -> None:
    site.blocked = lambda key: len(key) == 10 and key.startswith("20")  # assignments only
    assert _run("2027") == 1
    assert sum(site.blocked(k) for k in site.asked) == 5  # stopped, not 86 refusals
    assert _stored(tmp_path) == [f"official_nba_l2m/2027/{OCTOBER}.json"]  # the reports still ran
    assert "stopping: 5 fetches failed in a row" in capsys.readouterr().out


def test_a_blocked_list_page_fails_the_run(site, tmp_path) -> None:
    site.blocked = lambda key: "last-two-minute" in key
    assert _run("2027") == 1
    assert _stored(tmp_path) == ["official_nba_referee_assignments/2027/2026-12-25.json"]


@pytest.mark.parametrize(("today", "failed"), [((2026, 10, 20), 0), ((2026, 11, 1), 1)])
def test_no_list_page_is_normal_only_before_november(tmp_path, today, failed) -> None:
    def no_page(season: int):
        raise NoDataError("404")

    counts = stage.capture_reports(
        2027, tmp_path, dt.date(*today), listed=no_page, fetch=None, max_errors=5
    )
    assert counts["failed"] == failed


def test_a_refused_request_for_the_list_fails_that_season_only(tmp_path) -> None:
    def refused(season: int):
        raise ValueError("HTTP 400")

    counts = stage.capture_reports(
        2027, tmp_path, dt.date(2026, 12, 26), listed=refused, fetch=None, max_errors=5
    )
    assert counts == {"failed": 1}


def test_a_refused_request_for_a_file_is_a_failure(tmp_path) -> None:
    def refused(key: str):
        raise ValueError("HTTP 400")

    counts = stage.capture(["a", "b"], tmp_path, fetch=refused, rows=dict, max_errors=5)
    assert counts["failed"] == 2


def test_probe_asks_for_assigned_games_the_page_leaves_out(tmp_path) -> None:
    stage._write_atomic(tmp_path / stage.ASSIGNMENTS / "2026" / "2026-06-13.json", GAMES)
    asked = []
    for probe in (False, True):
        stage.capture_reports(
            2026,
            tmp_path,
            dt.date(2026, 9, 1),
            listed=lambda season: ["0022500100"],
            fetch=lambda g: asked.append(g) or {"l2m": []},
            max_errors=5,
            probe=probe,
        )
    assert asked == ["0022500100", "0022500100", FINALS_G5]


def test_every_request_takes_a_proxy_and_a_failed_one_moves_to_the_next() -> None:
    class Pool:
        urls = iter(["http://u:p@1.1.1.1:80", "http://u:p@2.2.2.2:80"])

        def next(self):
            return next(self.urls)

    seen = []

    def call(x, proxy):
        seen.append(proxy["https"])
        if len(seen) == 1:
            raise AssetFetchError("blocked")
        return x

    assert stage.through_pool(call, Pool(), lambda: None)("k") == "k"
    assert seen == ["http://u:p@1.1.1.1:80", "http://u:p@2.2.2.2:80"]


def test_without_a_pool_a_failure_is_not_repeated() -> None:
    calls = []

    def call(x, proxy):
        calls.append(proxy)
        raise AssetFetchError("blocked")

    empty = type("Pool", (), {"next": lambda self: None})()
    with pytest.raises(AssetFetchError):
        stage.through_pool(call, empty, lambda: None)("k")
    assert calls == [None]


def test_proxy_credentials_never_reach_the_log(tmp_path, capsys) -> None:
    def fetch(key):
        raise AssetFetchError("Cannot connect to proxy http://user:secret@1.2.3.4:80")

    stage.capture(["a"], tmp_path, fetch=fetch, rows=dict, max_errors=5)
    out = capsys.readouterr().out
    assert "http://1.2.3.4:80" in out and "secret" not in out


@pytest.mark.parametrize(
    ("season", "first", "last"),
    [
        (2016, dt.date(2015, 12, 2), dt.date(2016, 9, 30)),  # the feed's first day
        (2020, dt.date(2019, 10, 1), dt.date(2020, 10, 11)),  # the bubble ran into October
        (2021, dt.date(2020, 10, 12), dt.date(2021, 9, 30)),
        (2027, dt.date(2026, 10, 1), dt.date(2026, 12, 25)),  # up to yesterday
    ],
)
def test_season_days(season: int, first: dt.date, last: dt.date) -> None:
    days = stage.season_days(season, dt.date(2026, 12, 26))
    assert (days[0], days[-1], len(days)) == (first, last, (last - first).days + 1)


def test_the_feeds_first_day_is_stored(site, tmp_path, monkeypatch) -> None:
    """Its G League and WNBA blocks have ``Table1`` inside ``Table``: needs sdv-py #2116."""
    monkeypatch.setattr(stage, "season_days", lambda season, today: [dt.date(2015, 12, 2)])
    assert _run("2016") == 0
    (day,) = _stored(tmp_path)
    assert day == "official_nba_referee_assignments/2016/2015-12-02.json"
    assert stage._games(json.loads((tmp_path / day).read_text())) == {"nba": 9, "gl": 0, "wnba": 0}


def test_seasons_before_the_feeds_ask_nothing(site) -> None:
    assert _run("2015") == 0
    assert site.asked == []


def test_check_makes_no_request(site, capsys) -> None:
    assert _run("--check", "2026:2027") == 0
    assert site.asked == []
    assert "season 2027: 0 of 86 days stored" in capsys.readouterr().out


def _pipeline(*args: str, **env: str) -> str:
    return subprocess.run(
        ["bash", "scripts/run_pipeline.sh", *args],
        cwd=REPO, env={**os.environ, **env}, capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip


@pytest.mark.parametrize(
    ("mode", "runs"), [("daily", True), ("backfill", False), ("repair", False)]
)
def test_only_the_daily_run_has_the_stage(mode: str, runs: bool) -> None:
    out = _pipeline("-m", mode, DRY_RUN="1")
    assert ("16_official_nba" in out) == runs
    if runs:  # before the commit stage, which saves what it wrote
        assert out.index("16_official_nba") < out.index("40_commit")


def test_a_hanging_site_does_not_hold_up_the_chain(tmp_path) -> None:
    slow = tmp_path / "python"
    slow.write_text("#!/bin/sh\nexec sleep 30\n")
    slow.chmod(0o755)
    out = _pipeline("-k", "16", NBA_VENV_PYTHON=str(slow), OFFICIAL_NBA_MAX_SECS="1")
    assert "16_official_nba.sh failed (rc=124) -- advisory, continuing" in out


def test_its_failure_does_not_stop_the_chain() -> None:
    out = _pipeline("-k", "16", NBA_VENV_PYTHON=shutil.which("false") or "/bin/false")
    assert "16_official_nba.sh failed" in out and "advisory, continuing" in out
