-- 02_players: Cricsheet's people registry, per match and overall.
-- Players are keyed on the registry id. Names are short forms like 'V Kohli'.

create or replace table registry as
select
    match_id,
    unnest(map_keys(people))   as player_name,
    unnest(map_values(people)) as player_id
from (
    select match_id, json_transform(info -> '$.registry.people', '"MAP(VARCHAR, VARCHAR)"') as people
    from raw_matches
);

create or replace table match_players as
with squads as (
    select match_id, json_transform(info -> '$.players', '"MAP(VARCHAR, VARCHAR[])"') as squads
    from raw_matches
),
teams as (
    select match_id, unnest(map_keys(squads)) as team, unnest(map_values(squads)) as names
    from squads
),
squad_players as (
    select match_id, team, unnest(names) as player_name
    from teams
)
select sp.match_id, sp.team, sp.player_name, r.player_id
from squad_players sp
join registry r using (match_id, player_name);

create or replace table players as
select
    mp.player_id,
    arg_max(mp.player_name, mi.match_date) as player_name,   -- most recent spelling
    min(mi.match_date)                      as first_match,
    max(mi.match_date)                      as last_match,
    count(distinct mp.match_id)             as matches
from match_players mp
join match_info mi using (match_id)
group by mp.player_id;
