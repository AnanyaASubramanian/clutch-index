# Seeds

Small, hand-maintained reference tables loaded into DuckDB by the pipeline.

## `competitions.csv`

Which Cricsheet events the pipeline keeps, by `info.event.name`, and the competition each
belongs to: `IPL`, `T20WC` for the men's T20 World Cup (Cricsheet has used three names
for it over the years), or `ASIA_CUP` for the men's T20 Asia Cup (two names). Only T20
matches are kept, so 50-over Asia Cups never load. Every other event in the downloaded
archives, such as bilateral T20Is and qualifiers, is dropped when the raw files are read.

## `competition_info.csv`

One row per competition: everything the pipeline and the site need to know about it.

| column | meaning |
|---|---|
| `key` | short id used in the site's JSON and URLs |
| `label`, `short_label` | display names |
| `pool` | which pool (`pools.csv`) its players are indexed in |
| `organiser` | ICC, ACC, BCCI: the site's "ICC events only" preset uses it |
| `era_window`, `era_history` | scoring level = average first-innings total of the last `era_window` matches from the competitions listed in `era_history` |
| `league_stage_label`, `league_games` | what its non-knockout games are called |
| `match_label_prefix` | "World Cup" in "2016 World Cup final, ..."; empty for the IPL |
| `super_round` | stage name for an unlabelled second round robin (the Asia Cup's Super Four): numbered games with no group, after the last group game |

## `pools.csv`

A pool is a set of competitions whose players are indexed against each other: `ipl`, and
`intl` (every international tournament). `min_innings` is the knockout innings at which a
player counts toward the pool's spread and percentiles; `talent_pool` is whose records
measure the spread of talent (`all`, or `knockout` for international cricket, where group
games include Associate nations).

## `match_stage_overrides.csv`

Matches Cricsheet files under the wrong stage, set by hand by match id. Today: the 2016
Asia Cup qualifying round, filed under the main event. Its stage, `Qualifier`, is excluded
like any other qualifier.

## `stage_map.csv`

Maps Cricsheet's `info.event.stage` values to our stage model:

| column | meaning |
|---|---|
| `stage` | `league` (league / group games, including World Cup first rounds and Super 8 / 10 / 12), `playoff`, `third_place`, or `qualifier` (excluded) |
| `is_elimination` | the loser is out of the tournament (every World Cup semi-final and final, Asia Cup finals). `Qualifier 1` and Asia Cup `Super Four` games are playoffs but **not** elimination matches: losing one doesn't knock a team out |
| `is_final` | the tournament final |

Matches with no `event.stage` but a `match_number` are league games. If a stage value
isn't in this table, the match is logged to `reports/unclassified_matches.csv` instead of
being guessed. To classify it, add a row here.

## `venue_aliases.csv`

Grounds that have been renamed, so their matches count as one venue
(`sql/07_venues.sql`). `name` is the Cricsheet venue name with everything after the first
comma removed (the city or district), `venue` is the name to use. City suffixes and city
spellings (Bangalore / Bengaluru) are handled by that rule and need no row here. The
Sardar Patel Stadium, Motera is merged into the Narendra Modi Stadium although the ground
was rebuilt, because Cricsheet already files the 2015 games on the old ground under the
new name (the pitch rating only reads a venue's last 40 matches, so they age out). Every
mapping is listed in `reports/venue_mapping.csv`.

## `dl_revisions.csv`

When rain reduces a match, Cricsheet records the **final** revised target and overs, but
not *when* the revision happened. The pipeline works this out on its own where it can
(see `sql/05_matches_and_balls.sql`). Where it can't, a row here gives the number of legal
balls bowled in that innings before the revision. Balls bowled after that point are
modeled against the revised target. Balls bowled before it are dropped from
win-probability scope.

Each row should be checked against a match report (ESPNcricinfo or similar), and
`note` should say what happened.

## `venue_names.csv`

Short display names for grounds whose full names are long (`Bharat Ratna Shri Atal Bihari
Vajpayee Ekana Cricket Stadium` → `Ekana Stadium`). `venue_id` is the ground's id in the
`venues` table; `short_name` is what the site shows. Grounds without a row keep their full
name.
