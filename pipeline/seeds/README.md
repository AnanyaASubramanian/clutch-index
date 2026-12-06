# Seeds

Small, hand-maintained reference tables loaded into DuckDB by the pipeline.

## `stage_map.csv`

Maps Cricsheet's `info.event.stage` values to our stage model:

| column | meaning |
|---|---|
| `stage` | `league` (league / group games), `playoff`, or `third_place` |
| `is_elimination` | the loser is out of the tournament. `Qualifier 1` is a playoff but **not** an elimination match, because its loser gets a second chance in Qualifier 2 |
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
