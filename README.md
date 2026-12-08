# The Clutch Index

**Who actually shows up when it matters most?**

The Clutch Index measures how cricketers perform under pressure in T20 cricket, and in
knockout matches in particular. A ball-by-ball win-probability model rates how much each
delivery could swing a match (*leverage*). Each player then gets credit for the
**Win Probability Added (WPA)** they produce. Comparing a player's WPA in ordinary games
with their WPA in knockouts, in the IPL and in international tournaments (the men's T20
World Cup and T20 Asia Cup), gives the Clutch Index.

> All six phases are built: the pipeline, the win-probability model, the Clutch Index for
> the IPL (2008–2026), the men's T20 World Cup (2007–2026) and the men's T20 Asia Cup
> (2016, 2022, 2025), and the website.
>
> **Live site:** https://ananyaasubramanian.github.io/clutch-index/

## How it works

```
Cricsheet JSON ──► DuckDB (SQL) ──► win-probability model ──► WPA & Clutch Index ──► static JSON ──► static site
   pipeline/data/raw   pipeline/sql      pipeline/clutch/model     pipeline/clutch/metrics    site/data         site/
```

| Folder | What's in it |
|---|---|
| `pipeline/` | Python + DuckDB. Downloads the data, builds clean tables, trains models, exports JSON |
| `pipeline/sql/` | The transformations, as numbered SQL files run in order |
| `pipeline/seeds/` | Hand-maintained reference tables: stage mapping and rain-revision points ([details](pipeline/seeds/README.md)) |
| `pipeline/clutch/model/` | Win-probability models, validation and report figures |
| `pipeline/clutch/metrics/`, `pipeline/sql/metrics/` | Leverage, WPA credit, the Clutch Index and its robustness check |
| `pipeline/reports/` | Data-quality reports, the [model validation write-up](pipeline/reports/model/README.md) and the [Clutch Index write-up](pipeline/reports/clutch/README.md) |
| `site/` | Static site: HTML, CSS and vanilla JS, D3 from a CDN, deployed to GitHub Pages. `site/data/` holds the JSON from `make export` (committed, because GitHub Pages can't run the pipeline) |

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
| `venues`, `venue_map` | ground / raw name | One id per ground (`matches.venue_id`): city suffixes stripped, renamed grounds merged via `seeds/venue_aliases.csv`; every mapping in `reports/venue_mapping.csv` |

### Match stages

| `stage` | Includes | `is_elimination` |
|---|---|---|
| `league` | League and group games (World Cup first rounds and Super 8 / 10 / 12 too) | false |
| `playoff` | Qualifier 1, Eliminator, Qualifier 2, semi-finals, Final; Asia Cup Super Four | **true**, except Qualifier 1 and Super Four (losing one game doesn't knock a team out) |
| `third_place` | The 2010 third-place play-off. Not in either knockout set | false |

Stages come from Cricsheet's `event.stage` field. League games are identified by
`event.match_number`. If an IPL match has neither field, a fallback rule classifies it by
date (see `sql/01_match_info.sql`). Cricsheet doesn't label the Asia Cup's Super Four:
in an edition with a group stage, numbered games with no group played after the last group
game are Super Four games (the `super_round` column of `seeds/competition_info.csv`).
`reports/edition_stages.csv` shows how every edition was classified, and by which rule.
Anything that still can't be classified goes into
`reports/unclassified_matches.csv`, and the pipeline never guesses. Every IPL match
through 2026 is currently classified.

### Competitions

Two Cricsheet archives are downloaded: the IPL and every men's T20 international. Only
T20 matches of the events listed in [`seeds/competitions.csv`](pipeline/seeds/competitions.csv)
are kept: the IPL (`IPL`), the men's T20 World Cup (`T20WC`) and the men's T20 Asia Cup
(`ASIA_CUP`). Bilateral T20Is and qualifiers are dropped. Everything else about a
competition lives in [`seeds/competition_info.csv`](pipeline/seeds/competition_info.csv)
and [`seeds/pools.csv`](pipeline/seeds/pools.csv), so adding one means adding rows, not
code. Cricsheet has no file for the 2024 World Cup semi-final between South Africa and
Afghanistan, or for any Afghanistan game at the 2022 and 2025 Asia Cups.

- The win-probability model trains on **IPL matches only** and scores every other
  competition as matches it has never seen: an out-of-sample test, reported in
  `reports/model/reliability_world_cups.png`. After adding a competition, `make score`
  scores it with the saved model, no retraining.
- Scoring levels are tracked per competition: the last 60 IPL matches, or the last 20
  World Cup matches. Asia Cup T20s are few and years apart, so they read the last 20
  World Cup and Asia Cup matches together.
- Players are indexed within a *pool*: the IPL, or International (T20 World Cup and Asia
  Cup T20 together). International players count toward the spread and percentiles at 3
  knockout innings (IPL: 6), since a tournament has only a few knockouts.

### Venues and pitches

- **One id per ground.** City suffixes are stripped and renamed grounds merged
  (`sql/07_venues.sql`, [`seeds/venue_aliases.csv`](pipeline/seeds/venue_aliases.csv));
  every mapping is in `reports/venue_mapping.csv`.
- **Par score** (`sql/08_pitch.sql`): the first-innings total to expect at a ground in
  that era. It is the era's par times a venue factor: how freely runs came at the ground
  (run rate over both innings, as a share of its era's) in its last 40 completed matches
  *before that day*, shrunk toward the average (`n / (n + 15)`), so a ground with little
  history sits near average. Dividing by the era takes out rising scores (Impact Player
  seasons) and the gap between competitions.
- **Labels:** Flat / Balanced / Bowler-friendly by terciles of the factor over all
  matches. Grounds differ less than people think: about ±5% between the extremes,
  against about ±19% from one match to the next, so the middle third spans only
  -1.2% to +1.1%. `reports/venue_ratings.csv` ranks every ground as it stands today.
- **In the model:** the par goes into both win-probability models (see below).
- **Conditions:** how a match actually scored against its par (runs per over). Known
  only afterwards, so it is for analysis, never a model input.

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

## Win probability

Every ball gets a win probability before and after it is bowled. In plain terms:

- **Chase:** a logistic regression on runs needed, balls left, wickets in hand, and
  required and current run rates, with a few shape terms and a small calibration for the
  start and the final overs of a chase.
- **First innings:** forecast the final total (a range, not a single number), then ask the
  chase model how often each total gets chased down. The two innings join up exactly at
  the break.
- **Era-adjusted runs:** scoring has risen from about 160 to about 195 per innings since the
  early 2010s, so runs are rescaled to a common scale, like adjusting prices for inflation.
- **Venue par:** each ground's par (above) is one more input, so a run on a slow pitch
  counts for a little more than the same run on a flat one. It makes no measurable
  difference to accuracy, and moves Clutch Indexes by under 1 point on average (3 at most):
  [with vs without](pipeline/reports/model/README.md#the-venue-input-with-vs-without),
  [who moved](pipeline/reports/clutch/venue_effect.md).
- **Team-neutral by design:** the model doesn't know the teams or players, so WPA credits
  what a player did relative to an average side in the same situation.

Tested on seasons the model never saw (2025–26), with leave-one-season-out checks
for every playoff game and close death-overs chase. Full details, results and the
models that didn't make the cut are in the
[model write-up](pipeline/reports/model/README.md).

![Win probability through famous close finishes](pipeline/reports/model/wp_curves.png)

## The Clutch Index

- **Leverage:** how much a ball *could* swing the match before it is bowled, scaled so an
  average ball is 1.0.
- **WPA:** each ball's change in win probability goes to the striker (or the batter who
  was out) and, with the sign flipped, to the bowler.
- **Clutch Index:** a player's WPA per knockout innings, blended toward average when the
  sample is small (credibility weighting), on a 0–100 scale where 50 is average. Each
  index comes with a range from resampling the knockout matches, because a knockout
  record is only a handful of games.
- **Quadrants:** knockout vs league performance: Big-Game Hunter, Rises to the Occasion,
  Flat-Track Bully, Quiet in Big Games.

A robustness check rebuilds the whole index from a model that never saw the season it is
scoring. The two versions share the same top 25 in every view (rank correlation 0.99 or
higher). Details, parameters and limitations are in the
[Clutch Index write-up](pipeline/reports/clutch/README.md).

## Running locally

Run `make serve` and open [the local site](http://127.0.0.1:8000/#/).
It uses the checked-in JSON, so you can preview it without retraining or downloading
the raw data. The [design reference](design/mockup.html) is a standalone HTML file you
can open beside it.

The pipeline requires Python 3.11+.

> **macOS certificate error?** With Python from python.org, `make data` can fail with
> `CERTIFICATE_VERIFY_FAILED`. Run **Install Certificates.command** from the Python folder
> in Applications (e.g. `/Applications/Python 3.11/`) once, then try again.

```bash
make serve       # serve site/ at http://127.0.0.1:8000
make data        # download Cricsheet data and build pipeline/data/clutch.duckdb
make db          # rebuild the database from already-downloaded files (offline)
make model       # train and validate the win-probability models (~5 min)
make score       # score every ball with the saved model, no retraining (new competitions)
make export      # leverage, WPA, Clutch Index, robustness check; writes site/data/
make build-data  # download, build, model and export, end to end
make test        # run the pytest suite
make lint        # ruff lint + format check
make og          # re-render the link-preview image (needs Google Chrome)
```

Explore the database with the DuckDB CLI or Python:

```sql
select stage_label, count(*) from matches where competition = 'IPL' group by 1;
```

## The site

| Page | What it shows |
|---|---|
| Dashboard | Clutch vs Choke chart with a player search (`#/?player=v-kohli` shows only that player), leaderboard, a Clutch Card, the season's biggest swing. A Filters panel picks competitions, seasons, stage, role (incl. all-rounders), teams, pitch (Flat / Balanced / Bowler-friendly), grounds, minimum samples and quadrants; the index is recomputed in the browser from `site/data/cells.json` (`site/js/engine.js`, checked against the pipeline by `tests/test_engine_parity.py`), and every filter lives in the URL hash |
| Player Cards | Every player with an IPL playoff or international knockout innings; each has a shareable Clutch Card per pool (IPL, International), including WPA per innings on flat vs bowler-friendly pitches |
| Big Moments | The biggest single balls and overs in IPL playoffs and international knockouts, and each IPL season's biggest over |
| Myth Busters | Big-game claims tested against the data ([how verdicts are set](pipeline/clutch/metrics/myths.py)) |
| Venues | Every ground ranked by its era-adjusted par score, with its pitch label, matches and average first-innings total; a ground links to the dashboard filtered to it |
| Method | Plain-language notes on the model, WPA, the index and its limits |

### Deploying

Every push to `main` that touches `site/` publishes it to GitHub Pages
([workflow](.github/workflows/pages.yml)). There's no build step: the site is static
files, and its data is the committed `site/data/`. To update the numbers, run
`make export` and commit `site/data/`. One-time setup: in the repository's
**Settings → Pages**, set **Source** to **GitHub Actions**.

The link-preview image `site/og-image.png` is rendered from
[`design/og-image.html`](design/og-image.html) with `make og`.

## Roadmap

- [x] **Phase 1:** Data download, parsing, DuckDB, stage tagging (IPL)
- [x] **Phase 2:** Win-probability model and calibration
- [x] **Phase 3:** Leverage, WPA, Clutch Index, JSON export
- [x] **Phase 4:** Website: Dashboard and player pages
- [x] **Phase 5:** Moments, Myths, Methodology, Open Graph image, deployment
- [x] **Phase 6:** ICC / T20I data and IPL vs International comparisons
