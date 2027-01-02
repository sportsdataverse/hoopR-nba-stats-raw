# RUNBOOK — NBA stats raw pipeline

Every operation on this repo is a numbered stage under `scripts/pipeline/`,
sequenced by the single orchestrator `scripts/run_pipeline.sh`. A daily refresh
and a cold backfill are **the same stages with different env**, not two
scripts — that separation is what let the two drivers drift apart previously,
one growing a census gate and a commit loop while the other grew the
schedule-master rebuild, and neither having the other's.

## Stages

| # | Stage | Does | Idempotent? | Needs network |
|---|---|---|---|---|
| 00 | `00_preflight.sh` | Import preflight, proxy env, and a `--check` on each capture stage that sizes the work without fetching | yes | no |
| 10 | `10_season_endpoints.sh` | Season-level payloads. Persists `leaguegamelog`, the game index 11 and 12 read back | yes | **yes** |
| 11 | `11_game_endpoints.sh` | Per-game whole-game payloads | yes | **yes** |
| 12 | `12_period_boxscores.sh` | Per-period boxscores, sized from each game's persisted play-by-play | yes | **yes** |
| 15 | `15_injury_report.sh` | Official NBA injury report (league PDFs on `ak-static.cms.nba.com`, not stats.nba.com; Akamai 403s the droplet IP, so it rotates the proxy pool when `PROXY_*` is set), yesterday..today ET; one JSON per date under `injury_report/{END}/`, only changed slots kept | yes | **yes** |
| 16 | `16_official_nba.sh` | Last Two Minute reports and referee assignments from official.nba.com (not stats.nba.com; through the proxy pool when `PROXY_*` is set): what is not on disk yet, and the last 7 days again. | yes | **yes** |
| 17 | `17_player_movement.sh` | Transaction logs of the NBA, the G League and the WNBA from the leagues' sites (through the proxy pool), merged into `player_movement/{season}/{league}.json`. In no mode: `hoopR-nba-stats-data/scripts/daily_transactions.sh` runs it every day of the year | yes | **yes** |
| 20 | `20_refill_empty.sh` | Deletes payloads persisted as empty and refetches them | yes | **yes** |
| 30 | `30_schedule_master.sh` | Rebuilds the schedule master + coverage index | yes | no |
| 40 | `40_commit.sh` | Commit + push, one commit per season | yes | no |
| 50 | `50_publish_bundles.sh` | Refreshes the per-season tarballs on `nba-stats-raw-json` | yes | no |

Stages 15, 16 and 30 are **advisory**. The master (30) is a claim *about* the
payloads, so a failure there does not stop stage 40 from committing the payloads
themselves; the injury report (15) and official.nba.com (16) are separate sources whose failure must not
cost the day's stats.nba.com capture. Every other stage stops the chain on failure.

The capture stages 10 → 11 → 12 are ordered by a DATA dependency through the
store, not by shared memory: 10 persists the game index, 11 and 12 read it
back. Each can be run, resumed, re-run or skipped on its own.


### Python stages (`python/`)

One scope per stage — the directory listing IS the enumeration, same
convention as the `-data` siblings' `nba_stats_NN_*_creation.py`.

| # | Module | Scope | Reads | Invoked by |
|---|---|---|---|---|
| 01 | `nba_stats_01_season_endpoints.py` | season-level payloads | — | `10_season_endpoints.sh` |
| 02 | `nba_stats_02_game_endpoints.py` | one payload per game per endpoint | `leaguegamelog` on disk | `11_game_endpoints.sh` |
| 03 | `nba_stats_03_period_boxscores.py` | per-period boxscores | `leaguegamelog` + each game's `playbyplayv3` on disk | `12_period_boxscores.sh` |
| 04 | `nba_stats_04_injury_report.py` | official injury report, per report date (`--check` sizes it; dates `LO:HI` as `YYYY-MM-DD`) | the date's own JSON (probed slots) | `15_injury_report.sh`; history: `scripts/backfill_injury_report.sh` (manual, ~58k probes) |
| 05 | `nba_stats_05_game_reports.py` | nba.com Inside the Game blueprint game reports (www.nba.com, never stats.nba.com), one JSON per finished game under `blueprint/{END}/`, 2026-27 onward (`--check` sizes it) | the published schedule master (hoopR-nba-stats-data) + the season's own JSON | `ops/run_game_reports.sh`; daily: the Windows scheduled task below |
| 06 | `nba_stats_06_player_endpoints.py` | `playerawards` and `commonplayerinfo`, one payload per player under `{endpoint}/players/` (`LO:HI` picks the players active in those seasons; `--check` sizes it, `--refresh` asks again) | the newest `commonallplayers` on disk (stage 01) | **no mode** — run manually, then `git add` the two `players/` folders: the season commit script leaves them out |
| 07 | `nba_stats_07_gleague.py` | G League (league 20) plays, rotations, box scores and summaries, one JSON per finished game under `nbagl_stats/json/{endpoint}/{END}/`, newest season first (`--check` counts what is missing) | the season's `scheduleleaguev2`, which it fetches first | **no mode** — run manually: `timeout 280m .venv/bin/python python/nba_stats_07_gleague.py 2010:2026`, again until `--check` shows no gaps. The store is gitignored |
| 08 | `nba_stats_08_official_nba.py` | official.nba.com: one Last Two Minute report per listed game under `official_nba_l2m/{END}/` (2018-19 onward) and one file of referee assignments per day under `official_nba_referee_assignments/{END}/` (2015-12-02 onward; NBA, G League and WNBA in one file, so the WNBA twin needs no stage 08). `--check` counts what is stored, `--probe` also asks for games the list page leaves out | the season's list page; with `--probe` the stored assignments | `16_official_nba.sh`; history, by hand: `OFFICIAL_NBA_MAX_SECS=0 SEASONS=2016:2026 bash scripts/pipeline/16_official_nba.sh`, then `SEASONS=2019:2022 OFFICIAL_NBA_ARGS=--probe` for the reports the list pages leave out |
| 09 | `nba_stats_09_player_movement.py` | transaction logs, one file per season and league under `player_movement/`: NBA 2015-07-01 on, G League 2021-08-03 on, WNBA 2026-04-03 on. Season = END year from July 1; calendar year for the WNBA. The WNBA serves its current season only, so stored rows older than the answer are kept | the store's own files | `17_player_movement.sh` |
| 10 | `nba_stats_10_leaguegamelog_player_topup.py` | PLAYER variant of `leaguegamelog` | — | **no mode** — run manually |
| 20 | `nba_stats_20_refill_empty.py` | repair: empty `{}` payloads | the store | `20_refill_empty.sh` |
| 99 | `nba_stats_99_schedule_master_creation.py` | schedule master + coverage index | the whole store | `30_schedule_master.sh` |

Bands, so a new stage never renumbers its neighbours: **01-09** capture scopes,
**10-19** additive top-ups, **20-29** repair, **99** index rebuild. A retired
stage leaves a HOLE — the numbers must mean the same thing in the WNBA twin.

Every capture stage takes the same CLI: `[--check] [--game-ids=FILE] LO:HI`.
`--check` sizes the work and verifies the proxy pool without fetching.

Unnumbered modules are **import seams**, not stages — no `main()`, they capture
nothing:

- `_capture_runtime.py` — the plumbing every capture stage shares: league
  binding, per-endpoint season floors, proxy pool + sticky transport, progress
  heartbeat, health summary, and the game-index read. Kept in one place rather
  than duplicated three ways.
- `endpoints.py`, `period_capture.py`, `season_capture.py` — re-export the
  shared sdv-py engine.
- `schedule_master.py` — the logic stage 99 is a thin entry point over.

## Modes

| Mode | Seasons default | Stages | Workers |
|---|---|---|---|
| `daily` | current END-year season | `10,11,12,15,16,30,40` | 4 |
| `backfill` | `1996:current` | `00,10,11,12,20,30,40,50` | 6 |
| `repair` | current season | `20,30,40` | inherited |

```sh
bash scripts/run_pipeline.sh                        # daily, current season
bash scripts/run_pipeline.sh -m backfill            # cold backfill
bash scripts/run_pipeline.sh -m backfill -s 2015:2020
bash scripts/run_pipeline.sh -m repair -s 2019
bash scripts/run_pipeline.sh -k 11,12 -s 2026       # only these stages
DRY_RUN=1 bash scripts/run_pipeline.sh -m backfill  # print the plan, run nothing
```

Watch a run:

```sh
tail -f logs/pipeline_<mode>_<stamp>.log
```

Every run ends with a grep-able `[run] EXIT=<rc>` line. Do not trust an earlier
"complete" message — stages can print one before a later stage fails.

## Season convention

**Season = END year**, on disk, in CLI args and in commit labels: 1995-96 is
`1996`, and `2026` means 2025-26. October rolls the current season
forward, so for three months of the year the current season is not the calendar
year — `current_season()` in the orchestrator owns that math.

## Where it runs

Droplet cron, **not** GitHub Actions: `stats.nba.com` hangs rather than
errors on a datacenter IP, so no hosted runner can do the scrape. The only
in-repo workflow is offline tests. A cold backfill should be run by hand from a
residential IP, under tmux, with `ops/supervise_sweep.sh` as the
crash-restart wrapper and `ops/commit_loop.sh` committing finished seasons
on a timer so a crashed box cannot lose gigabytes of captured work.

## Rate tuning is env-only

Never hardcode pace — every knob is an environment variable so it can be
re-tuned without a code change:

| Env | Default | Meaning |
|---|---|---|
| `SEASONS` | per mode | Season or `LO:HI` range |
| `SCRAPE_WORKERS` | 4 daily / 6 backfill | Per-game fetch threads |
| `SEASON_REFRESH` | 1 daily / unset backfill | Stage 10 re-fetches season-level payloads that already exist (current-season index, aggregates, rosters) |
| `SDV_PY_NBA_STATS_TIMEOUT` | 90 | Per-request timeout (s) |
| `REFILL_APPLY` | 1 | `0` = stage 20 censuses only, refetches nothing |
| `DRY_RUN` | 0 | `1` = print the stage plan and exit |
| `STATS_RATE_HITS` / `STATS_RATE_WINDOW` | unset | Stages 01 and 07 make at most HITS calls per WINDOW seconds, over all threads; unset = no pacing in 01, one a second in 07 |

## Layout — drivers vs operational tools

`scripts/` holds **drivers only**, so what is on the daily path is obvious:

| Path | Role |
|---|---|
| `scripts/run_pipeline.sh` | the one orchestrator |
| `scripts/daily_refresh.sh` | shim → `-m daily` (the droplet cron entry) |
| `scripts/backfill.sh` | shim → `-m backfill` |
| `scripts/pipeline/NN_*.sh` | the numbered stages |
| `scripts/_venv.sh` | sourced interpreter resolver |

`ops/` holds recurring operational tools that are **not** pipeline stages and
are run by hand: `supervise_sweep.sh` (crash-restart wrapper),
`commit_loop.sh` (commits a long sweep as it runs), `commit_raw_json.sh`,
`refill_empty_payloads.sh`, `publish_season_bundles.sh` (or, with no checkout of the
store, the `Publish season bundles` workflow: it builds with the same script, compares each
bundle with git through `python/check_season_bundle.py`, and uploads only when every season
passed), and
`run_inside_the_game.sh` (the Inside the Game season endpoints, stage 01 narrowed
with `--endpoints`; its header has the run and watch commands).

### official.nba.com (stage 08): what the files hold

Files are kept as the league served them. When the history was saved (2026-12-27) they were
checked against the game logs and `nba_stats_officials`: crews for 14,314 of 14,326 games since
2015-12-02, and 3,353 of 3,354 report scores equal to the log. What to know before using them:

- A postponed game is listed on the day it was first set for and again on the day it was played,
  under one game id. A game that was called off is listed too. So join to the played games by
  game id and date.
- 2019-04-03 holds the NBA crews of April 4, so that day's 12 games have none here.
- Some officials carry another `official_id` than in the box scores, eight of them in 2015-16 and
  2016-17 and a few later: match those by name.
- A crew changed late in the day can differ from the box score, by one official in most cases.
- The report of 0022500392 gives the score as 119-114; the game log has 119-116.

### nba.com game reports (stage 05) — Windows box, daily

The blueprint reports live on www.nba.com, verified only from a residential
connection, so stage 05 runs on the Windows box, not the droplet:
`ops/run_game_reports.sh` (sequential, one request per `GAME_REPORT_DELAY`
seconds, default 2; resumable; logs to `logs/game_reports.log`). The game ids
come from the published schedule master, so it never calls stats.nba.com.

The daily refresh is a Windows scheduled task running from a dedicated sparse
clone, so its commit carries game reports and nothing else. Write `<clone>` as a
forward-slash path (`C:/Users/...`): `bash -c` drops the backslashes of a Windows one.

```sh
git clone --filter=blob:none --sparse https://github.com/sportsdataverse/hoopR-nba-stats-raw <clone>
cd <clone> && git sparse-checkout set python ops scripts tests nba_stats/json/blueprint && uv sync
schtasks /Create /TN sdv-nba-game-reports /SC DAILY /ST 09:00 /F \
  /TR "\"C:\Program Files\Git\bin\bash.exe\" -c \"cd <clone> && SYNC=1 COMMIT=1 bash ops/run_game_reports.sh\""
schtasks /Query /TN sdv-nba-game-reports /V /FO LIST   # check it
schtasks /Delete /TN sdv-nba-game-reports /F           # remove it
```

The task pulls, captures the new finished games (about 15 a day, a minute),
commits `nba_stats/json/blueprint/{END}` as `NBA Stats Update (Start: E End: E)`
and pushes to main; hoopR-nba-stats-data's nightly compiles it.

## Legacy entry points

`daily_refresh.sh` and `backfill_nba_stats_raw.sh` are kept as thin shims that
delegate to the orchestrator, so the droplet cron entry and any muscle memory
keep working. New work goes in a stage, never in a shim.
