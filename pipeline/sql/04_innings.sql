-- 04_innings: one row per innings (super overs included, flagged).

create or replace table innings as
with file_innings as (
    select
        m.match_id,
        cast(i.innings_no as integer)                                 as innings_no,
        cast(i.inn ->> '$.target.runs' as integer)                    as target_runs,
        cast(i.inn ->> '$.target.overs' as double)                    as target_overs,
        coalesce(json_array_length(i.inn -> '$.absent_hurt'), 0)::int as absent_hurt,
        m.info ->> '$.outcome.method'                                 as outcome_method,
        cast(m.info ->> '$.overs' as double)                          as match_overs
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
),
-- Some older files (13 matches of the 2014 World Cup) leave out the chase target. With no
-- rain rule in the match, it can only be the first-innings total plus one, off the full
-- allotment of overs.
targets as (
    select
        b.match_id,
        b.innings_no,
        b.innings_no = 2 and not b.is_super_over and fi.target_runs is null
            and fi.outcome_method is null                         as fallback,
        coalesce(fi.target_runs, case when fallback then first.runs + 1 end)   as target_runs,
        coalesce(fi.target_overs, case when fallback then fi.match_overs end) as target_overs
    from balls b
    join file_innings fi using (match_id, innings_no)
    left join balls first on first.match_id = b.match_id and first.innings_no = 1
)
select
    b.*,
    coalesce(w.wickets, 0)::int as wickets,
    -- 'all out' allows for players who were absent hurt and could not bat
    coalesce(w.wickets, 0) >= 10 - fi.absent_hurt as all_out,
    t.target_runs,
    t.target_overs,
    -- Cricsheet writes overs in cricket notation: 9.2 overs = 9 overs and 2 balls = 56 balls
    (floor(t.target_overs) * 6 + round((t.target_overs - floor(t.target_overs)) * 10))::int
        as target_balls
from balls b
join file_innings fi using (match_id, innings_no)
join targets t using (match_id, innings_no)
left join wkts w using (match_id, innings_no);
