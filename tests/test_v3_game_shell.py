"""A per-game placeholder capture is re-fetched, real data is kept (#16)."""

from __future__ import annotations

import json

from nba_stats_raw_scrape._capture_runtime import is_v3_game_shell


def _write(tmp_path, payload) -> object:
    p = tmp_path / "0022600004.json"
    p.write_text(json.dumps(payload), encoding="utf-8")
    return p


def test_playertrack_shell_is_detected(tmp_path):
    # Shape of nba_stats/json/boxscoreplayertrackv3/2027/0022600004.json as captured.
    empty = {"teamId": 0, "players": [], "statistics": None}
    p = _write(
        tmp_path, {"meta": {}, "boxScorePlayerTrack": {"homeTeam": empty, "awayTeam": empty}}
    )
    assert is_v3_game_shell(p)


def test_real_capture_is_kept(tmp_path):
    team = {"teamId": 1610612748, "players": [{"personId": 1}]}
    p = _write(tmp_path, {"boxScorePlayerTrack": {"homeTeam": team, "awayTeam": team}})
    assert not is_v3_game_shell(p)


def test_play_by_play_without_actions_is_a_shell(tmp_path):
    # playbyplayv3/2027/0062600001.json as captured 2026-10-01, ten weeks before the game.
    empty = {"game": {"gameId": "0062600001", "videoAvailable": 0, "actions": []}}
    assert is_v3_game_shell(_write(tmp_path, {"meta": {"version": 1}, **empty}))
    real = {"game": {"gameId": "0022600260", "videoAvailable": 1, "actions": [{"actionNumber": 2}]}}
    assert not is_v3_game_shell(_write(tmp_path, {"meta": {"version": 1}, **real}))


def test_boxscore_with_null_teams_is_a_shell(tmp_path):
    # boxscoredefensivev2/2027/0062600001.json; 363 of the season's first 453 files look like it.
    body = {
        "gameId": "0062600001",
        "awayTeamId": 0,
        "homeTeamId": 0,
        "homeTeam": None,
        "awayTeam": None,
    }
    assert is_v3_game_shell(_write(tmp_path, {"meta": {}, "boxScoreDefensive": body}))
    one = {**body, "homeTeam": {"teamId": 1610612738}, "awayTeam": {"teamId": 1610612759}}
    assert not is_v3_game_shell(_write(tmp_path, {"meta": {}, "boxScoreDefensive": one}))


def _sets(resource, *rows):
    sets = [{"name": f"set{i}", "headers": ["TEAM_ID"], "rowSet": r} for i, r in enumerate(rows)]
    return {"resource": resource, "parameters": {}, "resultSets": sets}


def test_v2_payload_missing_a_teams_rows_is_a_shell(tmp_path):
    row = [[1610612748]]
    # gamerotation/2027/0062600001.json has no rows; 0022600260.json has none for the away team.
    assert is_v3_game_shell(_write(tmp_path, _sets("gamerotation", [], [])))
    assert is_v3_game_shell(_write(tmp_path, _sets("gamerotation", [], row * 3)))
    assert not is_v3_game_shell(_write(tmp_path, _sets("gamerotation", row, row)))
    assert is_v3_game_shell(_write(tmp_path, _sets("infographicfanduelplayer", [])))
    # Other V2 endpoints answer a finished game with some empty sets: never a shell.
    assert not is_v3_game_shell(_write(tmp_path, _sets("boxscoresummaryv2", row, [])))


def test_unreadable_is_a_shell(tmp_path):
    bad = tmp_path / "torn.json"
    bad.write_text("{", encoding="utf-8")
    assert is_v3_game_shell(bad)


def _summary(status, home_inactives, away_inactives):
    def team(inactives):
        return {"teamId": 1610612738, "inactives": inactives}

    return {
        "boxScoreSummary": {
            "gameStatus": status,
            "homeTeam": team(home_inactives),
            "awayTeam": team(away_inactives),
        }
    }


def test_final_summary_with_no_inactives_is_a_shell(tmp_path):
    # Shape of boxscoresummaryv3/2027/0022600001.json as captured 2026-10-21.
    assert is_v3_game_shell(_write(tmp_path, _summary(3, [], [])))


def test_summary_with_inactives_or_not_final_is_kept(tmp_path):
    one = [{"personId": 1}]
    assert not is_v3_game_shell(_write(tmp_path, _summary(3, one, [])))
    assert not is_v3_game_shell(_write(tmp_path, _summary(3, [], one)))
    assert not is_v3_game_shell(_write(tmp_path, _summary(2, [], [])))


def _hustle(*rows):
    # Shape of hustlestatsboxscore as captured 2026-12-24.
    headers = ["GAME_ID", "TEAM_ID", "TEAM_ABBREVIATION", "TEAM_CITY", "PLAYER_ID", "PLAYER_NAME"]
    return {
        "resource": "hustlestatsboxscore",
        "resultSets": [{"name": "PlayerStats", "headers": headers, "rowSet": list(rows)}],
    }


def test_hustle_without_a_real_player_is_a_shell(tmp_path):
    assert is_v3_game_shell(_write(tmp_path, _hustle()))
    assert is_v3_game_shell(_write(tmp_path, _hustle([None] * 6)))
    assert is_v3_game_shell(_write(tmp_path, _hustle(["", 0, "", "", 0, ""])))


def test_hustle_with_players_is_kept(tmp_path):
    row = ["0022300061", 1610612743, "DEN", "Denver", 203999, "Nikola Jokic"]
    assert not is_v3_game_shell(_write(tmp_path, _hustle(row)))
