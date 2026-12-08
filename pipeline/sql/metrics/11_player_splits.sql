-- 11_player_splits: per-player totals by role, pool and match split.
--
-- A pool is a set of competitions indexed together (seeds/pools.csv): the IPL, and
-- International (T20 World Cup + Asia Cup T20).
--
-- Splits (a player-ball can sit in several):
--   all          every in-scope ball
--   league       league-stage matches
--   playoff      all playoffs (Qualifier 1, Eliminator, Qualifier 2, Final, old semis;
--                World Cup semis and finals; Asia Cup Super Four and finals)
--   elimination  playoffs where the loser goes out (all except Qualifier 1 and Super Four)
-- The 2010 third-place play-off is in 'all' only.
--
-- 'balls' is the credibility exposure: balls faced (plus dismissals off wides or at the
-- non-striker's end) for batters, deliveries bowled for bowlers.

create or replace table player_match as
select
    player_id, role, match_id,
    any_value(innings_no)      as innings_no,
    any_value(team)            as team,
    any_value(opponent)        as opponent,
    any_value(season)          as season,
    any_value(match_date)      as match_date,
    any_value(competition)     as competition,
    any_value(pool)            as pool,
    any_value(stage)           as stage,
    any_value(is_elimination)  as is_elimination,
    count(*)                   as balls,
    sum(wpa)                   as wpa,
    sum(wpa_oos)               as wpa_oos,
    sum(wpa_nv)                as wpa_nv,
    sum(runs)                  as runs,
    count(*) filter (where faced)       as balls_faced,
    count(*) filter (where dismissal)   as dismissals,
    avg(leverage)              as avg_leverage,
    max(leverage)              as max_leverage
from player_balls
group by all;

-- Readable match labels for reports and the site: "2016 Final, ..." for the IPL,
-- "2016 World Cup final, ..." and "2025 Asia Cup super four, ..." for tournaments with a
-- match_label_prefix in seeds/competition_info.csv.
create or replace view match_labels as
select
    m.match_id,
    m.season || ' '
        || case when ci.match_label_prefix is not null
                then ci.match_label_prefix || ' ' || lower(coalesce(m.stage_label, 'group stage'))
                else coalesce(m.stage_label, 'League') end
        || ', ' || m.team_batting_first || ' v ' || m.team_batting_second  as match_label
from matches m
join competition_info ci using (competition);

create or replace table player_splits as
with splits(split) as (values ('all'), ('league'), ('playoff'), ('elimination')),
tagged as (
    select pb.*, s.split
    from player_balls pb
    join splits s
      on s.split = 'all'
      or (s.split = 'league'      and pb.stage = 'league')
      or (s.split = 'playoff'     and pb.stage = 'playoff')
      or (s.split = 'elimination' and pb.is_elimination)
)
select
    player_id,
    role,
    pool,
    split,
    count(distinct match_id)                           as innings,
    count(*)                                           as balls,
    sum(wpa)                                           as wpa,
    sum(wpa_oos)                                       as wpa_oos,
    sum(wpa_nv)                                        as wpa_nv,
    sum(runs)                                          as runs,
    count(*) filter (where faced)                      as balls_faced,
    count(*) filter (where dismissal)                  as dismissals,
    avg(leverage)                                      as avg_leverage,
    -- high-leverage balls (leverage >= the threshold set by the pipeline)
    count(*) filter (where high_leverage)              as hl_balls,
    count(*) filter (where high_leverage and faced)    as hl_balls_faced,
    coalesce(sum(runs) filter (where high_leverage), 0) as hl_runs,
    coalesce(sum(wpa) filter (where high_leverage), 0)  as hl_wpa,
    count(*) filter (where high_leverage and dismissal) as hl_dismissals,
    count(*) filter (where not high_leverage and faced) as ll_balls_faced,
    coalesce(sum(runs) filter (where not high_leverage), 0) as ll_runs
from tagged
group by all;

-- The site's building blocks: additive totals per player, role, competition, season, team
-- and stage bucket, from which the site recomputes the Clutch Index for any set of
-- competitions and seasons (site/js/engine.js mirrors clutch/metrics/clutch_index.py).
-- wpa_sq (sum of squared ball WPA) gives the within-player ball variance the
-- credibility weights need.
--   bucket  L league / group games, P playoff where the loser survives (Qualifier 1,
--           Super Four), E elimination playoff, O anything else (2010 third-place game)
--   venue_id, pitch  the ground and its pre-match label (sql/08_pitch.sql), for the site's
--           Pitch and Venue filters and the Clutch Card's flat vs tough pitches tile
create or replace table player_cells as
select
    player_id,
    role,
    competition,
    season,
    team,
    m.venue_id,
    pb.pitch,
    case when stage = 'league' then 'L'
         when stage = 'playoff' and is_elimination then 'E'
         when stage = 'playoff' then 'P'
         else 'O' end                                   as bucket,
    count(distinct match_id)                           as innings,
    count(*)                                           as balls,
    sum(wpa)                                           as wpa,
    sum(wpa * wpa)                                     as wpa_sq,
    sum(runs)                                          as runs,
    count(*) filter (where faced)                      as balls_faced,
    count(*) filter (where dismissal)                  as dismissals,
    count(*) filter (where high_leverage)              as hl_balls,
    count(*) filter (where high_leverage and faced)    as hl_balls_faced,
    coalesce(sum(runs) filter (where high_leverage), 0) as hl_runs,
    count(*) filter (where not high_leverage and faced) as ll_balls_faced,
    coalesce(sum(runs) filter (where not high_leverage), 0) as ll_runs
from player_balls pb
join (select match_id, venue_id from matches) m using (match_id)
group by all;

-- Matches played in any role, per the same keys: the all-rounder view's denominator.
create or replace table player_match_cells as
select
    player_id,
    competition,
    season,
    team,
    m.venue_id,
    pb.pitch,
    case when stage = 'league' then 'L'
         when stage = 'playoff' and is_elimination then 'E'
         when stage = 'playoff' then 'P'
         else 'O' end                                   as bucket,
    count(distinct match_id)                           as matches
from player_balls pb
join (select match_id, venue_id from matches) m using (match_id)
group by all;
