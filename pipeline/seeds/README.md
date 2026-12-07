# Seeds

Small, hand-maintained reference tables loaded into DuckDB by the pipeline.

## `competitions.csv`

Which Cricsheet events the pipeline keeps, by `info.event.name`, and the competition each
belongs to: `IPL`, or `ICC` for the men's T20 World Cup (Cricsheet has used three names
for it over the years). Every other event in the downloaded archives, such as bilateral
T20Is and World Cup qualifiers, is dropped when the raw files are read.

## `stage_map.csv`

Maps Cricsheet's `info.event.stage` values to our stage model:

| column | meaning |
|---|---|
| `stage` | `league` (league / group games, including World Cup first rounds and Super 8 / 10 / 12), `playoff`, or `third_place` |
| `is_elimination` | the loser is out of the tournament (every World Cup semi-final and final). `Qualifier 1` is a playoff but **not** an elimination match, because its loser gets a second chance in Qualifier 2 |
| `is_final` | the tournament final |

Matches with no `event.stage` but a `match_number` are league games. If a stage value
isn't in this table, the match is logged to `reports/unclassified_matches.csv` instead of
being guessed. To classify it, add a row here.

## `dl_revisions.csv`

When rain reduces a match, Cricsheet records the **final** revised target and overs, but
not *when* the revision happened. The pipeline works this out on its own where it can
(see `sql/05_matches_and_balls.sql`). Where it can't, a row here gives the number of legal
balls bowled in that innings before the revision. Balls bowled after that point are
modeled against the revised target. Balls bowled before it are dropped from
win-probability scope.

Each row should be checked against a match report (ESPNcricinfo or similar), and
`note` should say what happened.
