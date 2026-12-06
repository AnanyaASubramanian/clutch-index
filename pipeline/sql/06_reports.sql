-- 06_reports: data-quality and coverage views, exported to reports/ as CSV.

-- Matches whose stage couldn't be determined. Fix them by extending seeds/stage_map.csv.
create or replace view report_unclassified_matches as
select match_id, competition, season, match_date, event_name, stage_raw, match_number, team1, team2
from match_info
where stage is null
order by match_date;

-- Every rain-affected or shortened innings and what the pipeline did with it.
create or replace view report_rain_affected_innings as
select
    m.match_id,
    m.match_date,
    m.competition,
    m.stage_label,
    m.team1 || ' v ' || m.team2           as fixture,
    m.outcome_method,
    sc.innings_no,
    sc.scope_rule,
    sc.scheduled_balls,
    sc.target_runs,
    sc.scope_from_legal_ball,
    sc.override_note,
    count(b.ball_seq) filter (where b.in_wp_scope) as balls_in_scope,
    count(b.ball_seq)                              as balls_total
from matches m
join innings_scope sc using (match_id)
left join balls b on b.match_id = sc.match_id and b.innings_no = sc.innings_no
where (m.overs_reduced or m.dl_affected) and not m.is_excluded
group by all
order by m.match_date, sc.innings_no;

-- Knockout sample sizes per player, for choosing the minimum-sample filter.
-- An innings counts if the player faced at least one ball / bowled at least one ball.
create or replace view player_innings as
select distinct b.match_id, b.batter_id as player_id, 'bat' as role,
       m.competition, m.stage, m.is_elimination
from balls b join matches m using (match_id)
where not b.is_super_over and not m.is_excluded
union
select distinct b.match_id, b.bowler_id, 'bowl',
       m.competition, m.stage, m.is_elimination
from balls b join matches m using (match_id)
where not b.is_super_over and not m.is_excluded;

create or replace view report_knockout_sample_sizes as
select
    p.player_id,
    p.player_name,
    pi.role,
    count(*) filter (where pi.stage = 'league')    as league_innings,
    count(*) filter (where pi.stage = 'playoff')   as playoff_innings,
    count(*) filter (where pi.is_elimination)      as elimination_innings
from player_innings pi
join players p using (player_id)
group by all
order by playoff_innings desc, elimination_innings desc, p.player_name;
