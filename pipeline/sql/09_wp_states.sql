-- 09_wp_states: inputs for the win-probability models.
--
--   wp_states   one row per in-scope ball: game state before and after it, plus the label
-- The era (match_era) and the venue's pre-match par factor (match_pitch) come from
-- 08_pitch.sql. Only the factor goes in: the match's own conditions are known only after it.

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
    p.venue_factor,
    p.pitch,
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
join match_pitch p using (match_id)
where b.in_wp_scope;
