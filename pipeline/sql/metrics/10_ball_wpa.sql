-- 10_ball_wpa: Win Probability Added on every in-scope ball, and who gets the credit.
--
-- Runs after `make model`, which writes ball_wp (win probability before/after each ball)
-- and ball_leverage. All win probabilities are from the batting side's point of view.
--
--   ball_wpa      one row per ball: the swing, leverage, and the credited players
--   player_balls  one row per (ball, player credited on it): the batting and bowling ledgers
--
-- Credit rules
--   Batting  the striker gets the ball's swing. If a batter is out on the ball, the
--            dismissed batter gets it (so a non-striker run out carries their own
--            dismissal). Wides go to no batter: the striker couldn't play them.
--   Bowling  the bowler is charged the opposite swing on every ball they deliver,
--            including wides, no-balls, byes and run-outs. Fielding isn't modeled
--            separately, so it lands on the bowler.

create or replace table ball_wpa as
with outs as (
    select match_id, innings_no, ball_seq,
           any_value(player_out_id)     as player_out_id,
           any_value(kind)              as dismissal_kind,
           bool_or(credited_to_bowler)  as bowler_wicket
    from dismissals
    where counts_as_wicket
    group by all
)
select
    b.match_id,
    b.innings_no,
    b.ball_seq,
    b.season,
    b.match_date,
    b.competition,
    ci.pool,
    b.stage,
    b.is_elimination,
    b.batting_team,
    b.bowling_team,
    b.over_no,
    b.ball_in_over,
    b.batter_id,
    b.non_striker_id,
    b.bowler_id,
    b.runs_batter,
    b.runs_total,
    b.wides,
    b.noballs,
    b.byes,
    b.legbyes,
    b.penalty,
    b.is_legal,
    b.score_before,
    b.wickets_before,
    b.legal_balls_before,
    b.target_runs,
    b.scheduled_balls,
    o.player_out_id,
    o.dismissal_kind,
    coalesce(o.bowler_wicket, false)                 as bowler_wicket,
    w.wp_before,
    w.wp_after,
    w.wp_after - w.wp_before                         as wpa,
    w.wp_after_oos - w.wp_before_oos                 as wpa_oos,
    -- from the same model without the venue input (what the venue adjustment changed)
    w.wp_after_nv - w.wp_before_nv                   as wpa_nv,
    p.pitch,
    l.leverage,
    coalesce(o.player_out_id, case when b.wides = 0 then b.batter_id end)
                                                     as batting_credit_id
from balls b
join ball_wp w       using (match_id, innings_no, ball_seq)
join ball_leverage l using (match_id, innings_no, ball_seq)
left join outs o     using (match_id, innings_no, ball_seq)
join match_pitch p   using (match_id)
join competition_info ci on ci.competition = b.competition;

create or replace table player_balls as
with ledger as (
    -- Striker: every ball they faced, plus a wide they were stumped off.
    select *,
           batter_id                                        as player_id,
           'bat'                                            as role,
           batting_team                                     as team,
           bowling_team                                     as opponent,
           case when batting_credit_id = batter_id then wpa else 0 end     as credit,
           case when batting_credit_id = batter_id then wpa_oos else 0 end as credit_oos,
           case when batting_credit_id = batter_id then wpa_nv else 0 end  as credit_nv,
           runs_batter                                      as runs,
           wides = 0                                        as faced,
           coalesce(player_out_id = batter_id, false)       as dismissal
    from ball_wpa
    where wides = 0 or player_out_id = batter_id
    union all
    -- Non-striker dismissed (run out, obstructing the field): the swing is theirs.
    select *, non_striker_id, 'bat', batting_team, bowling_team, wpa, wpa_oos, wpa_nv,
           0, false, true
    from ball_wpa
    where player_out_id = non_striker_id
    union all
    -- Bowler: every ball, charged the opposite swing. Runs conceded exclude byes,
    -- leg-byes and penalty runs, as in the official bowling figures.
    select *, bowler_id, 'bowl', bowling_team, batting_team, -wpa, -wpa_oos, -wpa_nv,
           runs_total - byes - legbyes - penalty, is_legal, bowler_wicket
    from ball_wpa
)
select
    match_id, innings_no, ball_seq, season, match_date, competition, pool, stage, is_elimination,
    player_id, role, team, opponent, credit as wpa, credit_oos as wpa_oos, credit_nv as wpa_nv,
    pitch, leverage, runs, faced, dismissal,
    leverage >= getvariable('high_leverage') as high_leverage
from ledger
where player_id is not null;
