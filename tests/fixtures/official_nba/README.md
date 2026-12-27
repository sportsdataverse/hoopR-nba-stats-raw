# official.nba.com captures

Real answers from official.nba.com, used by `tests/test_official_nba_capture.py`. Fetched with a
Chrome desktop User-Agent and stored as served. The ones dated 2026-09-26 are the copies in
sportsdataverse-py (`tests/nba/fixtures/official_nba/`).

| File | URL | Captured | Notes |
| --- | --- | --- | --- |
| `l2m_json_0042500405.json` | `/l2m/json/0042500405.json` | 2026-09-26 | 2026 Finals game 5, played 2026-06-13, 21 graded calls |
| `l2m_json_0022600009.json` | `/l2m/json/0022600009.json` | 2026-12-26 | played 2026-10-23, last changed 2026-10-29 |
| `l2m_json_0022500002_no_report_s3_403.xml` | `/l2m/json/0022500002.json` | 2026-09-26 | HTTP 403 with S3's `AccessDenied`: the game has no report |
| `l2m_listing_2026-27.html` | `/2026-27-nba-officiating-last-two-minute-reports/` | 2026-12-26 | 140 reports |
| `referee_assignments_2026-06-13.json` | `/wp-json/api/v1/get-game-officials?date=2026-06-13` | 2026-09-26 | NBA and WNBA games |
| `referee_assignments_2026-12-24.json` | same, `date=2026-12-24` | 2026-12-26 | a day without games in any league |
| `referee_assignments_2015-12-02.json` | same, `date=2015-12-02` | 2026-12-26 | the feed's first day: 9 NBA games; the other leagues' blocks have `Table1` inside `Table` |
| `referee_assignments_2026-12-27.json` | same, `date=2026-12-27` | 2026-12-26 | asked the evening before: no crews posted, all three blocks have that shape |
