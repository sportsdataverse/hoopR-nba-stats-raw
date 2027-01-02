# **hoopR-nba-stats-raw** <a href='https://hoopR.sportsdataverse.org/'><img alt="hoopR hex logo" src='https://raw.githubusercontent.com/sportsdataverse/hoopR/main/logo.png' align="right" width="20%" min-width="100px"/></a>

**Raw stats.nba.com data: one JSON file per game, endpoint and season, saved daily in season and built into tables by `hoopR-nba-stats-data`.**

<!-- badges: start -->

[![tests](https://img.shields.io/github/actions/workflow/status/sportsdataverse/hoopR-nba-stats-raw/tests.yml?branch=main&label=tests&logo=github&style=for-the-badge)](https://github.com/sportsdataverse/hoopR-nba-stats-raw/actions/workflows/tests.yml?query=branch%3Amain)
[![orphan scripts](https://img.shields.io/github/actions/workflow/status/sportsdataverse/hoopR-nba-stats-raw/orphan_scripts.yml?branch=main&label=orphan%20scripts&logo=github&style=for-the-badge)](https://github.com/sportsdataverse/hoopR-nba-stats-raw/actions/workflows/orphan_scripts.yml?query=branch%3Amain)
[![License: CC BY 4.0](https://img.shields.io/badge/License-CC%20BY%204.0-blue.svg?style=for-the-badge)](https://github.com/sportsdataverse/hoopR-nba-stats-raw/blob/main/LICENSE)
[![Contributors](https://img.shields.io/github/contributors/sportsdataverse/hoopR-nba-stats-raw?style=for-the-badge)](https://github.com/sportsdataverse/hoopR-nba-stats-raw/graphs/contributors)
[![GitHub stars](https://img.shields.io/github/stars/sportsdataverse/hoopR-nba-stats-raw?logo=github&style=for-the-badge)](https://github.com/sportsdataverse/hoopR-nba-stats-raw)
[![X Follow](https://img.shields.io/twitter/follow/SportsDataverse?color=blue&label=%40SportsDataverse&logo=x&style=for-the-badge)](https://x.com/SportsDataverse)

<!-- badges: end -->

## **hoopR NBA Stats workflow diagram**

This repository saves what stats.nba.com returns. [`hoopR-nba-stats-data`](https://github.com/sportsdataverse/hoopR-nba-stats-data)
compiles it into one table per season and publishes the releases.

```mermaid
  graph LR;
    S[stats.nba.com]-->A[hoopR-nba-stats-raw];
    A[hoopR-nba-stats-raw]-->B[hoopR-nba-stats-data];
    A[hoopR-nba-stats-raw]-->D[nba-stats-raw-json season bundles];
    B[hoopR-nba-stats-data]-->C1[nba_stats_schedules];
    B[hoopR-nba-stats-data]-->C2[nba_stats_pbp];
    B[hoopR-nba-stats-data]-->C3[nba_stats_possessions];
    B[hoopR-nba-stats-data]-->C4[nba_stats_game_lineups];
    B[hoopR-nba-stats-data]-->C5[nba_stats_lineups];
    B[hoopR-nba-stats-data]-->C6[nba_stats_shots];
    B[hoopR-nba-stats-data]-->C7[nba_stats_player_boxscores];
    B[hoopR-nba-stats-data]-->C8[nba_stats_team_boxscores];
    B[hoopR-nba-stats-data]-->C9[nba_stats_player_game_logs];
    B[hoopR-nba-stats-data]-->C10[nba_stats_player_season_stats];
    B[hoopR-nba-stats-data]-->C11[nba_stats_team_season_stats];
    B[hoopR-nba-stats-data]-->C12[nba_stats_game_rosters];
    B[hoopR-nba-stats-data]-->C13[nba_stats_rosters];
    B[hoopR-nba-stats-data]-->C14[nba_stats_standings];
    B[hoopR-nba-stats-data]-->C15[nba_stats_officials];
    B[hoopR-nba-stats-data]-->C16[nba_stats_coaches];
    B[hoopR-nba-stats-data]-->C17[nba_stats_draft];
    B[hoopR-nba-stats-data]-->C18[nba_stats_leaguedash];
```

```mermaid
flowchart TB;
    subgraph A[hoopR-nba-stats-raw];
        direction TB;
        A0[scripts/daily_refresh.sh]-->A1[python/nba_stats_01_season_endpoints.py];
        A1[python/nba_stats_01_season_endpoints.py]-->A2[python/nba_stats_02_game_endpoints.py];
        A2[python/nba_stats_02_game_endpoints.py]-->A3[python/nba_stats_03_period_boxscores.py];
        A3[python/nba_stats_03_period_boxscores.py]-->A4[python/nba_stats_10_leaguegamelog_player_topup.py];
        A4[python/nba_stats_10_leaguegamelog_player_topup.py]-->A5[python/nba_stats_20_refill_empty.py];
        A5[python/nba_stats_20_refill_empty.py]-->A6[python/nba_stats_99_schedule_master_creation.py];
        A6[python/nba_stats_99_schedule_master_creation.py]-->A7[ops/publish_season_bundles.sh];
    end;

    subgraph B[hoopR-nba-stats-data];
        direction TB;
        B0[scripts/daily_nba_stats_python_processor.sh]-->B1[python/nba_data_build/reshape];
        B1[python/nba_data_build/reshape]-->B2[python/nba_data_build/build.py];
        B2[python/nba_data_build/build.py]-->B3[python/nba_data_build/master.py];
        B3[python/nba_data_build/master.py]-->B4[python/nba_data_build/docs.py];
    end;

    subgraph C[sportsdataverse-data Releases];
        direction TB;
        C1[nba_stats_schedules];
        C2[nba_stats_pbp];
        C3[nba_stats_possessions];
        C4[nba_stats_game_lineups];
        C5[nba_stats_lineups];
        C6[nba_stats_shots];
        C7[nba_stats_player_boxscores];
        C8[nba_stats_team_boxscores];
        C9[nba_stats_player_game_logs];
        C10[nba_stats_player_season_stats];
        C11[nba_stats_team_season_stats];
        C12[nba_stats_game_rosters];
        C13[nba_stats_rosters];
        C14[nba_stats_standings];
        C15[nba_stats_officials];
        C16[nba_stats_coaches];
        C17[nba_stats_draft];
        C18[nba_stats_leaguedash];
    end;

    A-->B;
    B-->C;
```

`scripts/daily_refresh.sh` (raw) and
`scripts/daily_nba_stats_python_processor.sh` (data) are the drivers; the raw side
also publishes whole-season JSON bundles to its own `nba-stats-raw-json` release.
Stage numbers are intended build order, not run order.

## **What it produces**

The files are committed here, one commit per season. A season is the year it ends in: `2026` is 2025-26.

| Folder or file | What it holds |
|---|---|
| `nba_stats/json/{endpoint}/{season}/{game_id}.json` | Play-by-play, box scores and other per-game endpoints |
| `nba_stats/json/{endpoint}/{season}/{variant}.json` | Season endpoints, one file per season type and mode |
| `nba_stats/json/{endpoint}/{season}.json` | Season endpoints with a single answer, such as the draft |

The whole store is also published as one archive per season (`nba_stats_json_YYYY.tar.gz`) on the
[`nba-stats-raw-json`](https://github.com/sportsdataverse/hoopR-nba-stats-raw/releases/tag/nba-stats-raw-json) release, which is much
faster than reading the files one by one.

## **Usage**

### **Use the data**

Most people want the finished tables, not these files. [`hoopR`](https://hoopR.sportsdataverse.org/) loads them in R, and
[`sportsdataverse`](https://py.sportsdataverse.org/) loads them in Python.

- **Reprocess or recreate:** a backfill skips files already saved, so running it again fetches only what is missing. To fetch a file again, delete it first. The daily refresh fetches the current season's season-level files again each time.
- **To rebuild the tables** from the saved files, use `hoopR-nba-stats-data`.

### **Run order**

Daily flow (runs unattended as a scheduled job on a SportsDataverse server, not in GitHub
Actions):

```sh
bash scripts/daily_refresh.sh    # current END-year season sweep, then commit+push
```

Backfill flow (manual, in your own terminal):

```sh
bash scripts/backfill.sh 1996:2026        # cold backfill (default range)
SCRAPE_WORKERS=4 bash scripts/backfill.sh # gentler pace

# long ranges: crash-restart wrapper under tmux, + commit loop alongside
tmux new-session -d -s sweepsup 'bash ops/supervise_sweep.sh 1996:2026'
bash ops/commit_loop.sh <launcher_pid>              # commit seasons as they finish

bash ops/commit_raw_json.sh                         # stage+commit+push, one commit/season
bash ops/publish_season_bundles.sh                  # refresh .bundles/ release assets
```

Repair flow (recurring — run after any large sweep):

```sh
bash ops/refill_empty_payloads.sh --check           # census of empty {} captures, no network
bash ops/refill_empty_payloads.sh                   # delete + refetch exactly those
bash ops/refill_empty_payloads.sh 2015:2026         # or a season range / --endpoint <slug>
```

nba.com Inside the Game season endpoints (shot quality, gravity, leverage, zone
defense, handle score, dunk score; data from 2025-26, dunk score 2024-25), run by
hand from a residential IP:

```sh
bash ops/run_inside_the_game.sh                     # END years 2025:2027, resumable
tail -f logs/inside_the_game.log                    # watch it
```

nba.com Inside the Game blueprint game reports (stage 05; www.nba.com, never
stats.nba.com; one JSON per finished game, 2026-27 onward), from the Windows box.
The daily refresh is a scheduled task (RUNBOOK.md, "nba.com game reports"):

```sh
bash ops/run_game_reports.sh                        # current season, resumable, 1 request / 2 s
tail -f logs/game_reports.log                       # watch it
```

Official NBA injury report archive (stage 15, 2018-12-17 onward), run by hand,
resumable (every probed slot is recorded; commit the store afterwards with stage 40):

```sh
bash scripts/backfill_injury_report.sh 2018-12-17:2026-06-30   # pace: INJ_RATE_DELAY (default 0.5 s)
tail -f logs/injury_report_backfill.log                       # watch it
```

official.nba.com Last Two Minute reports (2018-19 onward) and referee assignments
(2015-12-02 onward), pipeline stage 16, part of the daily run:

```sh
bash scripts/run_pipeline.sh -k 16                  # current season: what is missing, and the last 7 days again
OFFICIAL_NBA_MAX_SECS=0 SEASONS=2016:2026 bash scripts/pipeline/16_official_nba.sh   # history, resumable
OFFICIAL_NBA_MAX_SECS=0 SEASONS=2019:2022 OFFICIAL_NBA_ARGS=--probe bash scripts/pipeline/16_official_nba.sh   # then the reports the list pages leave out
```

Transaction logs of the NBA, the G League and the WNBA (stage 17). A job of its own saves them
every day of the year, because the daily run rests in August and September:

```sh
bash scripts/run_pipeline.sh -k 17                  # three requests, a few seconds; then -k 40 commits
```

Watch a running job live:

```sh
tail -f "$(ls -t logs/nba_stats_raw_backfill_*.log | head -1)"   # backfill
tail -f logs/nba_stats_20_refill_empty.log                                    # repair
tail -f "$(ls -t logs/watchdog_*.log | head -1)"                 # supervisor
```

Pace/behavior tuning is env-only: `SCRAPE_WORKERS`,
`SDV_PY_NBA_STATS_TIMEOUT`, `HEARTBEAT_SECS`, `SESSION_MAX_REQUESTS`,
`SESSION_MAX_SECS`, `SESSION_SERVER_ERR_RETRIES` (see `CLAUDE.md` for the
full table and defaults).

### **Resume story**

Every stage is idempotent and re-runnable:

- **Sweeps** resume by presence: payloads already on disk are skipped, so
  Ctrl-C + rerun only fetches what's missing. Writes are atomic
  (tmp + rename); `*.json.tmp` is gitignored.
- **supervise_sweep.sh** relaunches a died sweep (each restart resumes),
  stops when every stage succeeds, and gives up after `MAX_RESTARTS` so a
  real crash loop surfaces.
- **commit_raw_json.sh / commit_loop.sh** are safe to re-run any time: only
  seasons with new or changed files produce a commit. The commit subject
  `NBA Stats Update (Start: YYYY End: YYYY)` is load-bearing — keep it
  verbatim.
- **Repair** exists because resume-by-presence has one blind spot: a payload
  persisted empty (`{}`) blocks its own refetch forever. The write guard now
  refuses empty payloads; `refill_empty_payloads.sh` repairs files already on
  disk. Deleted files are tracked in git, so `git checkout -- nba_stats/`
  undoes a bad run.

## **Repository layout**

<!-- BEGIN GENERATED: layout -->

```
hoopR-nba-stats-raw/
├── logs/   # per-run logs (gitignored where large)
├── nba_stats/
│   └── json/
├── ops/   # cron definitions and runbooks
│   ├── commit_loop.sh
│   ├── commit_raw_json.sh
│   ├── publish_season_bundles.sh
│   ├── refill_empty_payloads.sh
│   └── supervise_sweep.sh
├── python/   # Python pipeline stages, numbered in build order
│   ├── hoopr_nba_stats_raw_scrape.egg-info/
│   ├── nba_stats_raw_scrape/
│   ├── nba_stats_01_season_endpoints.py
│   ├── nba_stats_02_game_endpoints.py
│   ├── nba_stats_03_period_boxscores.py
│   ├── nba_stats_06_player_endpoints.py
│   ├── nba_stats_07_gleague.py
│   ├── nba_stats_08_official_nba.py
│   ├── nba_stats_09_player_movement.py
│   ├── nba_stats_10_leaguegamelog_player_topup.py
│   ├── nba_stats_20_refill_empty.py
│   └── nba_stats_99_schedule_master_creation.py
├── scripts/   # bash drivers (the daily/weekly entry points)
│   ├── pipeline/
│   ├── _venv.sh
│   ├── backfill.sh
│   ├── daily_refresh.sh
│   └── run_pipeline.sh
└── tests/   # test suite
    ├── test_endpoint_floor.py
    ├── test_period_count_from_disk.py
    ├── test_schedule_master.py
    ├── test_scraper_wiring.py
    ├── test_season_capture.py
    ├── test_targeted_game_ids.py
    └── test_twin_consistency.py
```

<!-- END GENERATED: layout -->

## **Reports & explainers**

<!-- BEGIN GENERATED: reports -->

| Report | What it is | Last updated |
|---|---|---|
| _none yet_ | — | — |

<!-- END GENERATED: reports -->

## **Automation & status**

<!-- BEGIN GENERATED: status -->

| workflow | schedule | last run |
|---|---|---|
| [![orphan_scripts.yml](https://github.com/sportsdataverse/hoopR-nba-stats-raw/actions/workflows/orphan_scripts.yml/badge.svg)](https://github.com/sportsdataverse/hoopR-nba-stats-raw/actions/workflows/orphan_scripts.yml) | on push / dispatch | 2026-08-27 |
| [![tests.yml](https://github.com/sportsdataverse/hoopR-nba-stats-raw/actions/workflows/tests.yml/badge.svg)](https://github.com/sportsdataverse/hoopR-nba-stats-raw/actions/workflows/tests.yml) | on push / PR / dispatch | 2026-08-28 |

| release tag | assets | size | last publish |
|---|---:|---:|---|
| [`nba-stats-raw-json`](https://github.com/sportsdataverse/hoopR-nba-stats-raw/releases/tag/nba-stats-raw-json) | 31 | 1,482.2 MB | 2026-07-28 |

<!-- END GENERATED: status -->

## **Consumers**

The packages that read what this repo produces:

- **R:** [hoopR](https://hoopR.sportsdataverse.org): docs at <https://hoopR.sportsdataverse.org>
- **Python:** [`sportsdataverse.nba (raw-store backend)`](https://github.com/sportsdataverse/sportsdataverse-py): docs at <https://py.sportsdataverse.org>

Related repositories:

- [hoopR-mbb-raw repository (source: ESPN)](https://github.com/sportsdataverse/hoopR-mbb-raw)
- [hoopR-mbb-data repository (source: ESPN)](https://github.com/sportsdataverse/hoopR-mbb-data)
- [hoopR-nba-raw repository (source: ESPN)](https://github.com/sportsdataverse/hoopR-nba-raw)
- [hoopR-nba-data repository (source: ESPN)](https://github.com/sportsdataverse/hoopR-nba-data)
- [hoopR-nba-stats-data repository (source: NBA Stats)](https://github.com/sportsdataverse/hoopR-nba-stats-data)
- [ncaa-mbb-hoops-raw repository (source: stats.ncaa.org)](https://github.com/sportsdataverse/ncaa-mbb-hoops-raw)
- [ncaa-mbb-hoops-data repository (source: stats.ncaa.org)](https://github.com/sportsdataverse/ncaa-mbb-hoops-data)

## **Stage inventory**

Every numbered pipeline stage in `python/` (auto-listed; run subsets with the `scripts/*.sh` drivers by number or name):

- `python/nba_stats_01_season_endpoints.py`
- `python/nba_stats_02_game_endpoints.py`
- `python/nba_stats_03_period_boxscores.py`
- `python/nba_stats_06_player_endpoints.py`
- `python/nba_stats_07_gleague.py`
- `python/nba_stats_08_official_nba.py`
- `python/nba_stats_09_player_movement.py`
- `python/nba_stats_10_leaguegamelog_player_topup.py`
- `python/nba_stats_20_refill_empty.py`
- `python/nba_stats_99_schedule_master_creation.py`

## **Maintainer setup**

- **Python 3 with [uv](https://docs.astral.sh/uv/).** These are the checks `tests.yml` runs:

  ```sh
  uv sync --frozen --dev
  uv run pytest -q -m "not archive"
  uv run ruff check python tests
  (for f in scripts/*.sh; do bash -n "$f" || exit 1; done)
  ```

Scrape drivers resolve the interpreter via `scripts/_venv.sh` (override with
`NBA_VENV_PYTHON`) — they deliberately do NOT use `uv run`, which would resync
the venv under a running sweep. Scrapes need ProxyBonanza creds
(`PROXY_ENDPOINT` / `PROXY_KEY` / `PROXY_PKG`): the backfill and repair
drivers read them from `~/.Renviron`; the scheduled job reads
`~/.config/sdv/env`. Values are never echoed or committed.

**Run scrapes from a residential IP only** — stats.nba.com *hangs* (never
errors) on datacenter/cloud IPs.

- **Secrets (names only):** `SDV_GH_TOKEN` lets a push start the builds in `hoopR-nba-stats-data`.
- Contributions are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) has the commit and pull request rules; run the checks above instead of its R package steps.

## **The SportsDataverse**

`hoopR-nba-stats-raw` is part of the [SportsDataverse](https://sportsdataverse.org/), a set of
open-source packages for sports data. It stores the raw stats.nba.com data behind the tables that `hoopR` and the Python package load.

| Package | Sport / Scope |
|---|---|
| [**cfbfastR**](https://cfbfastR.sportsdataverse.org/) | College football |
| [**hoopR**](https://hoopR.sportsdataverse.org/) | Men's basketball (NBA and NCAA) |
| [**wehoop**](https://wehoop.sportsdataverse.org/) | Women's basketball (WNBA and NCAA) |
| [**fastRhockey**](https://fastRhockey.sportsdataverse.org/) | Hockey (NHL and PWHL) |
| [**baseballr**](https://billpetti.github.io/baseballr/) | Baseball (MLB, MiLB, NCAA) |
| [**softballR**](https://github.com/sportsdataverse/softballR) | College softball |
| [**oddsapiR**](https://oddsapiR.sportsdataverse.org/) | Sports betting odds |
| [**recruitR**](https://recruitR.sportsdataverse.org/) | College football recruiting |
| [**usfootballR**](https://usfootballR.sportsdataverse.org/) | US soccer |
| [**cfbseedR**](https://cfbseedR.sportsdataverse.org/) · [**cfb4th**](https://cfb4th.sportsdataverse.org/) | CFB playoff simulation · fourth-down decisions |
| [**cfbplotR**](https://cfbplotR.sportsdataverse.org/) · [**sdvplotR**](https://sdvplotR.sportsdataverse.org/) · [**sportyR**](https://sportyR.sportsdataverse.org/) | Logos, colors, tables · playing surfaces |
| [**sportsdataverse-R**](https://r.sportsdataverse.org/) | Umbrella R metapackage |
| [**sportsdataverse-py**](https://py.sportsdataverse.org/) · [**sportsdataverse.js**](https://js.sportsdataverse.org/) | Python and Node.js |

See the full ecosystem at [sportsdataverse.org](https://sportsdataverse.org/).

## **Follow the [SportsDataverse](https://x.com/SportsDataverse) on X and star this repo**

[![X Follow](https://img.shields.io/twitter/follow/SportsDataverse?color=blue&label=%40SportsDataverse&logo=x&style=for-the-badge)](https://x.com/SportsDataverse)

[![GitHub stars](https://img.shields.io/github/stars/sportsdataverse/hoopR-nba-stats-raw.svg?color=eee&logo=github&style=for-the-badge&label=Star%20hoopR--nba--stats--raw&maxAge=2592000)](https://github.com/sportsdataverse/hoopR-nba-stats-raw)

## **Our Authors**

- [Saiem Gilani](https://x.com/saiemgilani)
  <a href="https://x.com/saiemgilani" target="blank"><img src="https://img.shields.io/twitter/follow/saiemgilani?color=blue&label=%40saiemgilani&logo=x&style=for-the-badge" alt="@saiemgilani" /></a>
  <a href="https://github.com/saiemgilani" target="blank"><img src="https://img.shields.io/github/followers/saiemgilani?color=eee&logo=Github&style=for-the-badge" alt="@saiemgilani" /></a>

Contributors: Jason Lee, Billy Fryer and Ross Drucker.

## **Code of Conduct**

This project has a [Code of Conduct](CODE_OF_CONDUCT.md). By contributing, you agree to follow it.

## **Citations**

To cite this data in publications, please use:

```bibtex
@misc{hoopR_nba_stats_raw,
  author = {Gilani, Saiem},
  title = {hoopR-nba-stats-raw: raw NBA Stats data for the SportsDataverse},
  url = {https://github.com/sportsdataverse/hoopR-nba-stats-raw},
  year = {2023}
}
```

## **License**

The data in this repository and its releases is licensed under the [Creative Commons Attribution 4.0 International license (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/); see [LICENSE](LICENSE). You may share and adapt SportsDataverse's part of it for any purpose, including commercially, as long as you give credit. Suggested credit: "Data: SportsDataverse (sportsdataverse.org), CC BY 4.0."

The license covers SportsDataverse's rights in the data: how it was collected, cleaned, joined and modeled. It doesn't grant rights a source holds itself, such as league or team names and logos or a provider's own terms, and it doesn't cover betting lines or odds that appear in the data.

How this applies to private research, commercial use and upstream providers' terms: see [DATA-USE.md](https://github.com/sportsdataverse/sportsdataverse-data/blob/main/DATA-USE.md).
