# The Clutch Index

**Who actually shows up when it matters most?**

The Clutch Index measures how cricketers perform under pressure in T20 cricket, and in
knockout matches in particular. A ball-by-ball win-probability model rates how much each
delivery could swing a match (*leverage*). Each player then gets credit for the
**Win Probability Added (WPA)** they produce. Comparing a player's WPA in ordinary games
with their WPA in knockouts, in both the IPL and ICC tournaments, gives the Clutch Index.

> 🚧 Work in progress. Phase 1 (data pipeline for the IPL) is complete.

## How it works

```
Cricsheet JSON ──► DuckDB (SQL) ──► win-probability model ──► WPA & Clutch Index ──► static JSON ──► Next.js site
   pipeline/data/raw   pipeline/sql      (Phase 2)                 (Phase 3)          web/public/data   (Phase 4–5)
```

| Folder | What's in it |
|---|---|
| `pipeline/` | Python + DuckDB. Downloads the data, builds clean tables, trains models, exports JSON |
| `pipeline/sql/` | The transformations, as numbered SQL files run in order |
| `pipeline/seeds/` | Hand-maintained reference tables: stage mapping and rain-revision points ([details](pipeline/seeds/README.md)) |
| `pipeline/reports/` | Data-quality reports written on every build |
| `web/` | Next.js static site *(coming in Phase 4)* |

## Data

Ball-by-ball data comes from [Cricsheet](https://cricsheet.org), under the Open Data
Commons Attribution License.

### Tables

| Table | Grain | Notes |
|---|---|---|
| `matches` | match | Stage, result, rain flags (`dl_affected`, `overs_reduced`), exclusion |
| `balls` | delivery | Pre-ball game state (score, wickets, legal balls, runs needed, balls left), `in_wp_scope` |
| `dismissals` | wicket | Who was out, and whether the bowler gets the credit |
| `innings`, `innings_scope` | innings | Totals, targets, and the length and target that applied |
| `players`, `match_players` | player / match | Keyed by Cricsheet registry ID |

### Match stages

| `stage` | Includes | `is_elimination` |
|---|---|---|
| `league` | League and group games | false |
| `playoff` | Qualifier 1, Eliminator, Qualifier 2, semi-finals, Final | **true**, except Qualifier 1 (its loser gets a second chance) |
| `third_place` | The 2010 third-place play-off. Not in either knockout set | false |

Stages come from Cricsheet's `event.stage` field. League games are identified by
`event.match_number`. If an IPL match has neither field, a fallback rule classifies it by
date (see `sql/01_match_info.sql`). Anything that still can't be classified goes into
`reports/unclassified_matches.csv`, and the pipeline never guesses. Every IPL match
through 2026 is currently classified.

### Rain-affected and incomplete matches

The rule: **a ball is used for win probability only if we know the innings length, and in
a chase the target, that applied when it was bowled.**

- **No result** matches are excluded entirely.
- **Matches shortened before the start** are modeled at their reduced length.
- **D/L matches** keep their first innings if it ran its full course. The chase is modeled
  against the *revised* target and balls, from the point of revision onward. Cricsheet
  records only the final revised target, not when the revision happened. When the data
  shows the target was set before the chase began, the whole chase is used. Otherwise the
  revision point comes from [`seeds/dl_revisions.csv`](pipeline/seeds/dl_revisions.csv),
  and if it isn't listed there the chase is left out. Every decision is listed in
  `reports/rain_affected_innings.csv`.
- **Super overs** are left out of win probability. A regulation tie counts as 0.5 for
  each side.
- `dl_affected` is set on both `matches` and `balls`, so rain-rule games can be dropped
  with a single filter.

## Running locally

Requires Python 3.11+.

> **macOS certificate error?** With Python from python.org, `make data` can fail with
> `CERTIFICATE_VERIFY_FAILED`. Run **Install Certificates.command** from the Python folder
> in Applications (e.g. `/Applications/Python 3.11/`) once, then try again.

```bash
make data    # download Cricsheet data and build pipeline/data/clutch.duckdb
make db      # rebuild the database from already-downloaded files (offline)
make test    # run the pytest suite
make lint    # ruff lint + format check
```

Explore the database with the DuckDB CLI or Python:

```sql
select stage_label, count(*) from matches where competition = 'IPL' group by 1;
```

## Roadmap

- [x] **Phase 1:** Data download, parsing, DuckDB, stage tagging (IPL)
- [ ] **Phase 2:** Win-probability model and calibration
- [ ] **Phase 3:** Leverage, WPA, Clutch Index, JSON export
- [ ] **Phase 4:** Website: Dashboard and player pages
- [ ] **Phase 5:** Moments, Myths, Methodology, Open Graph images, deployment
- [ ] **Phase 6:** ICC / T20I data and IPL vs International comparisons
