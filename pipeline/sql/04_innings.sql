-- 04_innings: one row per innings (super overs included, flagged).

create or replace table innings as
with file_innings as (
    select
        m.match_id,
        cast(i.innings_no as integer)                                 as innings_no,
        cast(i.inn ->> '$.target.runs' as integer)                    as target_runs,
        cast(i.inn ->> '$.target.overs' as double)                    as target_overs,
        coalesce(json_array_length(i.inn -> '$.absent_hurt'), 0)::int as absent_hurt
    from raw_matches m, unnest(cast(m.innings as json[])) with ordinality as i(inn, innings_no)
),
wkts as (
    select match_id, innings_no, count(*) filter (where counts_as_wicket) as wickets
    from dismissals
    group by all
),
balls as (
    select
        match_id,
        innings_no,
        any_value(batting_team)                 as batting_team,
        any_value(is_super_over)                as is_super_over,
        count(distinct over_no)::int            as overs_started,
        count(*) filter (where is_legal)::int   as legal_balls,
        sum(runs_total)::int                    as runs
    from deliveries
    group by all
)
select
    b.*,
    coalesce(w.wickets, 0)::int as wickets,
    -- 'all out' allows for players who were absent hurt and could not bat
    coalesce(w.wickets, 0) >= 10 - fi.absent_hurt as all_out,
    fi.target_runs,
    fi.target_overs,
    -- Cricsheet writes overs in cricket notation: 9.2 overs = 9 overs and 2 balls = 56 balls
    (floor(fi.target_overs) * 6 + round((fi.target_overs - floor(fi.target_overs)) * 10))::int
        as target_balls
from balls b
join file_innings fi using (match_id, innings_no)
left join wkts w using (match_id, innings_no);
