"""Offline tests for the transaction-log stage (python/nba_stats_09_player_movement.py)."""

from __future__ import annotations

import json

import nba_stats_09_player_movement as stage


def _row(day: str, player: int) -> dict:
    return {"TRANSACTION_TYPE": "Waive", "TRANSACTION_DATE": day, "PLAYER_ID": player}


def _stored(store, league):
    return {
        p.parent.name: [r["PLAYER_ID"] for r in json.loads(p.read_text())]
        for p in sorted((store / stage.ENDPOINT).glob(f"*/{league}.json"))
    }


def test_the_feed_rules_its_own_dates_and_older_rows_stay(tmp_path):
    stage.save(
        "wnba", [_row("2026-04-03", 1), _row("2026-09-20", 2), _row("2026-12-31", 3)], tmp_path
    )
    # the next season's file: last season is gone from it, and one December row was replaced
    stage.save("wnba", [_row("2026-12-31", 4), _row("2027-02-01", 5)], tmp_path)
    assert _stored(tmp_path, "wnba") == {"2026": [1, 2, 4], "2027": [5]}


def test_the_league_year_turns_over_on_july_1(tmp_path):
    rows = [_row("2026-06-30T00:00:00", 1), _row("2026-07-01T00:00:00", 2)]
    stage.save("nba", stage.rows_of({"NBA_Player_Movement": {"rows": rows}}), tmp_path)
    assert _stored(tmp_path, "nba") == {"2026": [1], "2027": [2]}
    # the same rows in another order write nothing
    assert stage.save("nba", rows[::-1], tmp_path)["files_written"] == 0


def test_a_short_answer_is_refused_and_the_other_leagues_are_saved(tmp_path, capsys):
    full = [_row("2026-10-01", i) for i in range(10)]
    stage.save("nba", full, tmp_path)

    def get(url):
        if "stats.nba.com" in url:
            return {"NBA_Player_Movement": {"rows": full[:4]}}
        if "gleague" in url:
            raise OSError("http://user:hunter2@1.2.3.4 refused")
        return full[:1]

    assert stage.capture(tmp_path, get) == 2
    assert len(_stored(tmp_path, "nba")["2027"]) == 10
    assert _stored(tmp_path, "wnba") == {"2026": [0]}
    assert "hunter2" not in capsys.readouterr().out
