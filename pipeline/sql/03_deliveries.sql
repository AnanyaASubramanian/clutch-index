-- 03_deliveries: one row per delivery, every innings including super overs.
-- Pure facts from the file. Game state and modeling scope are added in 05.

create or replace table deliveries as
with inns as (
    select m.match_id, cast(i.innings_no as integer) as innings_no, i.inn
    from raw_matches m, unnest(cast(m.innings as json[])) with ordinality as i(inn, innings_no)
),
overs as (
    select
        match_id,
        innings_no,
        inn ->> '$.team'                                          as batting_team,
        coalesce(cast(inn ->> '$.super_over' as boolean), false) as is_super_over,
        cast(o.ov ->> '$.over' as integer)                        as over_no,
        o.ov
    from inns, unnest(cast(inn -> '$.overs' as json[])) as o(ov)
),
dels as (
    select
        match_id, innings_no, batting_team, is_super_over, over_no,
        cast(d.ball_in_over as integer) as ball_in_over,
        d.del
    from overs, unnest(cast(ov -> '$.deliveries' as json[])) with ordinality as d(del, ball_in_over)
),
flat as (
    select
        match_id,
        innings_no,
        is_super_over,
        batting_team,
        over_no,
        ball_in_over,
        row_number() over (partition by match_id, innings_no order by over_no, ball_in_over)
                                                                   as ball_seq,
        del ->> '$.batter'                                         as batter,
        del ->> '$.non_striker'                                    as non_striker,
        del ->> '$.bowler'                                         as bowler,
        cast(del ->> '$.runs.batter' as integer)                   as runs_batter,
        cast(del ->> '$.runs.extras' as integer)                   as runs_extras,
        cast(del ->> '$.runs.total' as integer)                    as runs_total,
        coalesce(cast(del ->> '$.extras.wides' as integer), 0)     as wides,
        coalesce(cast(del ->> '$.extras.noballs' as integer), 0)   as noballs,
        coalesce(cast(del ->> '$.extras.byes' as integer), 0)      as byes,
        coalesce(cast(del ->> '$.extras.legbyes' as integer), 0)   as legbyes,
        coalesce(cast(del ->> '$.extras.penalty' as integer), 0)   as penalty,
        del -> '$.wickets'                                         as wickets_json
    from dels
)
select
    f.* exclude (wickets_json),
    (f.wides = 0 and f.noballs = 0)                       as is_legal,
    coalesce(json_array_length(f.wickets_json), 0)::int   as wicket_events,
    rb.player_id                                          as batter_id,
    rn.player_id                                          as non_striker_id,
    rw.player_id                                          as bowler_id,
    f.wickets_json
from flat f
left join registry rb on rb.match_id = f.match_id and rb.player_name = f.batter
left join registry rn on rn.match_id = f.match_id and rn.player_name = f.non_striker
left join registry rw on rw.match_id = f.match_id and rw.player_name = f.bowler;

-- Dismissals live in their own table: a delivery can (rarely) have more than one.
create or replace table dismissals as
with w as (
    select d.match_id, d.innings_no, d.ball_seq, d.bowler_id, unnest(cast(d.wickets_json as json[])) as w
    from deliveries d
    where d.wickets_json is not null
)
select
    d.match_id,
    d.innings_no,
    d.ball_seq,
    d.w ->> '$.kind'        as kind,
    d.w ->> '$.player_out'  as player_out,
    r.player_id             as player_out_id,
    d.bowler_id,
    -- 'retired hurt' / 'retired not out' are not dismissals: the batter may return,
    -- and they don't use up one of the team's ten wickets.
    (d.w ->> '$.kind') not in ('retired hurt', 'retired not out')      as counts_as_wicket,
    (d.w ->> '$.kind') in ('bowled', 'caught', 'caught and bowled', 'lbw', 'stumped', 'hit wicket')
                                                                        as credited_to_bowler
from w as d
left join registry r on r.match_id = d.match_id and r.player_name = (d.w ->> '$.player_out');

alter table deliveries drop column wickets_json;
