-- 07_wp_states: inputs for the win-probability models.
--
--   match_era   the scoring environment going into each match
--   wp_states   one row per in-scope ball: game state before and after it, plus the label

-- Era: average first-innings total of the previous 60 completed, full-length matches in
-- the same competition (about one IPL season), using only matches played on an
-- EARLIER date, so a model never sees results from the day it is predicting.
-- Before 20 matches of history exist (the start of 2008), the average is padded
-- toward a 160-run prior.
create or replace table match_era as
with completed_first_innings as (
    select match_id, competition, match_date, inn1_runs
    from matches
    where not is_excluded and not overs_reduced and scheduled_overs = 20
),
history as (
    select
        m.match_id,
        m.competition,
        m.match_date,
        h.n,
        h.total
    from matches m,
    lateral (
        select count(*) as n, coalesce(sum(inn1_runs), 0) as total
        from (
            select f.inn1_runs
            from completed_first_innings f
            where f.competition = m.competition and f.match_date < m.match_date
            order by f.match_date desc, f.match_id desc
            limit 60
        )
    ) h
)
select
    match_id,
    competition,
    match_date,
    n::int as era_matches,
    (total + 160.0 * greatest(0, 20 - n)) / (n + greatest(0, 20 - n)) as era_par
from history;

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
