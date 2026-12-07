"""``pace()``: the env-only call-rate knob of the season stage."""

from __future__ import annotations

import time

from nba_stats_raw_scrape import _capture_runtime as rt


def _two_calls() -> float:
    rt._last_call = 0.0
    rt.pace()
    t0 = time.monotonic()
    rt.pace()
    return time.monotonic() - t0


def test_unset_means_no_pacing(monkeypatch) -> None:
    monkeypatch.delenv("STATS_RATE_HITS", raising=False)
    monkeypatch.delenv("STATS_RATE_WINDOW", raising=False)
    assert _two_calls() < 0.05


def test_hits_per_window_spaces_calls(monkeypatch) -> None:
    monkeypatch.setenv("STATS_RATE_HITS", "2")
    monkeypatch.setenv("STATS_RATE_WINDOW", "0.4")
    assert _two_calls() >= 0.19
