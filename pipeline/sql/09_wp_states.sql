-- 07_wp_states: inputs for the win-probability models.
--
--   match_era   the scoring environment going into each match
--   wp_states   one row per in-scope ball: game state before and after it, plus the label

-- Era: average first-innings total of the previous N completed, full-length matches in
-- the competitions listed in the match's era_history (seeds/competition_info.csv; usually
-- just its own), using only matches played on an EARLIER date, so a model never sees
-- results from the day it is predicting.
--   IPL  N = 60, about one season.
--   T20 World Cup  N = 20. World Cups come every two years or so, and conditions change between
--        them (slow pitches in 2024, record scoring in 2026), so a short window tracks
--        each tournament once it is under way. 20 gave the smallest season-by-season
--        bias of the windows tried (15-60).
--   Asia Cup T20  N = 20, from T20 World Cup and Asia Cup games together: there are only
--        a few Asia Cup T20s, years apart, so on their own they'd be stale or missing.
--        World Cup eras don't read Asia Cup games, so their numbers are unchanged.
-- Before 20 matches of history exist (the start of IPL 2008 and the 2007 World Cup), the
-- average is padded toward a 160-run prior.
create or replace table match_era as
with window_size as (
    select competition, era_window as n_matches, unnest(string_split(era_history, ' ')) as source
    from competition_info
),
completed_first_innings as (
    select match_id, competition, match_date, inn1_runs
    from matches
    where not is_excluded and not overs_reduced and scheduled_overs = 20
),
history as (
    select m.match_id, f.inn1_runs
    from matches m
    join window_size w using (competition)
    join completed_first_innings f
      on f.competition = w.source and f.match_date < m.match_date
    qualify row_number() over (
        partition by m.match_id order by f.match_date desc, f.match_id desc
    ) <= any_value(w.n_matches) over (partition by m.match_id)
),
totals as (
    select match_id, count(*) as n, sum(inn1_runs) as total from history group by 1
)
select
    m.match_id,
    m.competition,
    m.match_date,
    coalesce(t.n, 0)::int as era_matches,
    (coalesce(t.total, 0) + 160.0 * greatest(0, 20 - coalesce(t.n, 0)))
        / (coalesce(t.n, 0) + greatest(0, 20 - coalesce(t.n, 0))) as era_par
from matches m
left join totals t using (match_id);

create or replace table wp_states as
select
    b.match_id,
    b.innings_no,
    b.ball_seq,
    b.season,
    b.match_date,
    b.competition,
    b.stage,
    b.is_elimination,
    b.dl_affected,
    b.batting_team,
    b.batter_id,
    b.bowler_id,
    e.era_par,
    b.scheduled_balls,
    b.target_runs,
    m.inn1_runs,
    -- before the ball
    b.score_before,
    b.wickets_before,
    b.legal_balls_before,
    -- after the ball
    b.score_before + b.runs_total                    as score_after,
    b.wickets_before + b.wickets_on_ball             as wickets_after,
    b.legal_balls_before + b.is_legal::int           as legal_balls_after,
    b.ball_seq = max(b.ball_seq) over (partition by b.match_id, b.innings_no)
                                                     as is_last_ball,
    b.batting_team_result                            as label
from balls b
join matches m using (match_id)
join match_era e using (match_id)
where b.in_wp_scope;
