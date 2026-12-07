-- 11_player_splits: per-player totals by role, competition and match split.
--
-- Splits (a player-ball can sit in several):
--   all          every in-scope ball
--   league       league-stage matches
--   playoff      all playoffs (Qualifier 1, Eliminator, Qualifier 2, Final, old semis)
--   elimination  playoffs where the loser goes out (all except Qualifier 1)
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
    any_value(stage)           as stage,
    any_value(is_elimination)  as is_elimination,
    count(*)                   as balls,
    sum(wpa)                   as wpa,
    sum(wpa_oos)               as wpa_oos,
    sum(runs)                  as runs,
    count(*) filter (where faced)       as balls_faced,
    count(*) filter (where dismissal)   as dismissals,
    avg(leverage)              as avg_leverage,
    max(leverage)              as max_leverage
from player_balls
group by all;

-- Readable match labels for reports and the site: "2016 Final, ..." for the IPL,
-- "2016 World Cup final, ..." for the T20 World Cup.
create or replace view match_labels as
select
    match_id,
    season || ' '
        || case when competition = 'ICC' then 'World Cup ' || lower(coalesce(stage_label, 'group stage'))
                else coalesce(stage_label, 'League') end
        || ', ' || team_batting_first || ' v ' || team_batting_second  as match_label
from matches;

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
    competition,
    split,
    count(distinct match_id)                           as innings,
    count(*)                                           as balls,
    sum(wpa)                                           as wpa,
    sum(wpa_oos)                                       as wpa_oos,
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
