-- 06_reports: data-quality and coverage views, exported to reports/ as CSV.

-- Matches whose stage couldn't be determined. Fix them by extending seeds/stage_map.csv.
create or replace view report_unclassified_matches as
select match_id, competition, season, match_date, event_name, stage_raw, match_number, team1, team2
from match_info
where stage is null
order by match_date, match_id;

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
order by m.match_date, m.match_id, sc.innings_no;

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
order by playoff_innings desc, elimination_innings desc, p.player_name, p.player_id, pi.role;

-- Match counts by competition and stage. 'elimination' is a subset of 'playoff'.
create or replace view report_match_counts as
select
    competition,
    count(*)                                                      as matches,
    count(*) filter (where is_excluded)                           as excluded,
    count(*) filter (where not is_excluded and stage = 'league')  as league,
    count(*) filter (where not is_excluded and stage = 'playoff') as playoff,
    count(*) filter (where not is_excluded and is_elimination)    as elimination,
    count(*) filter (where not is_excluded and stage = 'third_place') as third_place,
    count(*) filter (where stage is null)                         as unclassified,
    min(match_date)                                               as first_match,
    max(match_date)                                               as last_match
from matches
group by all
order by competition;

-- What happened to each shortened match: every in-scope ball kept, some, or none.
create or replace view report_rain_outcomes as
with per_match as (
    select
        m.match_id,
        m.competition,
        case when m.dl_affected then 'rain rule (D/L)' else 'reduced before start' end as kind,
        count(*) filter (where b.in_wp_scope)                    as kept,
        count(*) filter (where not b.is_super_over)              as regulation
    from matches m
    join balls b using (match_id)
    where (m.dl_affected or m.overs_reduced) and not m.is_excluded
    group by all
)
select
    competition,
    kind,
    count(*)                                                   as matches,
    count(*) filter (where kept = regulation)                  as fully_kept,
    count(*) filter (where kept > 0 and kept < regulation)     as partly_kept,
    count(*) filter (where kept = 0)                           as dropped,
    sum(kept)                                                  as balls_kept,
    sum(regulation - kept)                                     as balls_dropped
from per_match
group by all
order by competition, kind;

-- Players clearing each minimum-sample threshold.
create or replace view report_sample_thresholds as
with t(min_innings) as (values (4), (6), (8), (10))
select
    s.role,
    t.min_innings,
    count(*) filter (where s.playoff_innings >= t.min_innings)     as all_playoffs,
    count(*) filter (where s.elimination_innings >= t.min_innings) as elimination_only
from report_knockout_sample_sizes s, t
group by all
order by s.role, t.min_innings;

-- How every edition's matches were staged, and by which rule: Cricsheet's event.stage, the
-- IPL playoff fallback, the second-round rule (Asia Cup Super Four), a hand override, or
-- a numbered league / group game.
create or replace view report_edition_stages as
select
    competition,
    season,
    coalesce(stage, 'UNCLASSIFIED')     as stage,
    stage_label,
    is_elimination,
    stage_method,
    count(*)                            as matches,
    count(*) filter (where is_excluded) as excluded,
    min(match_date)                     as first_match,
    max(match_date)                     as last_match
from matches
group by all
order by competition, season, first_match, stage_label;
