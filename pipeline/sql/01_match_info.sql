-- 01_match_info: match-level facts plus stage tagging.
-- Variables: seeds_dir

create or replace table stage_map as
select *
from read_csv(
    getvariable('seeds_dir') || '/stage_map.csv',
    header = true,
    columns = {
        'raw_stage': 'VARCHAR', 'stage': 'VARCHAR', 'stage_label': 'VARCHAR',
        'is_elimination': 'BOOLEAN', 'is_final': 'BOOLEAN'
    }
);

create or replace table match_info as
with base as (
    select
        match_id,
        source,
        info ->> '$.event.name'                          as event_name,
        info ->> '$.event.stage'                         as stage_raw,
        cast(info ->> '$.event.match_number' as integer) as match_number,
        cast(info ->> '$.dates[0]' as date)              as match_date,
        info ->> '$.season'                              as season_label,
        info ->> '$.match_type'                          as match_type,
        info ->> '$.gender'                              as gender,
        cast(info ->> '$.overs' as integer)              as scheduled_overs,
        cast(info ->> '$.balls_per_over' as integer)     as balls_per_over,
        info ->> '$.teams[0]'                            as team1,
        info ->> '$.teams[1]'                            as team2,
        info ->> '$.toss.winner'                         as toss_winner,
        info ->> '$.toss.decision'                       as toss_decision,
        info ->> '$.venue'                               as venue,
        info ->> '$.city'                                as city,
        info ->> '$.outcome.winner'                      as outcome_winner,
        info ->> '$.outcome.result'                      as outcome_result,
        info ->> '$.outcome.eliminator'                  as super_over_winner,
        info ->> '$.outcome.method'                      as outcome_method,
        cast(info ->> '$.outcome.by.runs' as integer)    as win_by_runs,
        cast(info ->> '$.outcome.by.wickets' as integer) as win_by_wickets
    from raw_matches
),

with_competition as (
    select
        *,
        -- Cricsheet season labels are inconsistent ('2007/08' is IPL 2008, '2020/21' is
        -- IPL 2020), so the season is the calendar year of the match's first day.
        year(match_date) as season,
        case
            when event_name = 'Indian Premier League' then 'IPL'
            else 'OTHER'
        end as competition
    from base
),

-- Fallback for IPL playoffs with no event.stage: league games always carry a
-- match_number, so matches with neither field that fall after the season's last
-- numbered game are playoffs, labelled in date order by the playoff format.
league_end as (
    select competition, season, max(match_date) as last_league_date
    from with_competition
    where stage_raw is null and match_number is not null
    group by all
),

fallback_candidates as (
    select
        c.match_id,
        row_number() over (
            partition by c.competition, c.season order by c.match_date, c.match_id
        ) as rn,
        count(*) over (partition by c.competition, c.season) as n
    from with_competition c
    join league_end le using (competition, season)
    where c.competition = 'IPL'
      and c.stage_raw is null
      and c.match_number is null
      and c.match_date > le.last_league_date
),

fallback as (
    select
        match_id,
        case
            when n = 4 then ['Qualifier 1', 'Eliminator', 'Qualifier 2', 'Final'][rn]
            when n = 3 then ['Semi Final', 'Semi Final', 'Final'][rn]
        end as fallback_stage
    from fallback_candidates
),

resolved as (
    select
        c.*,
        coalesce(c.stage_raw, f.fallback_stage) as stage_key,
        case
            when c.stage_raw is not null then 'event.stage'
            when f.fallback_stage is not null then 'ipl_playoff_fallback'
            when c.match_number is not null then 'event.match_number'
        end as stage_method
    from with_competition c
    left join fallback f using (match_id)
)

select
    r.* exclude (stage_key),
    case
        when sm.stage is not null then sm.stage
        when r.stage_key is null and r.stage_method = 'event.match_number' then 'league'
    end as stage,                                   -- null = unclassified (see reports)
    case
        when sm.stage is not null then sm.stage_label
        when r.stage_key is null and r.stage_method = 'event.match_number' then 'League'
    end as stage_label,
    coalesce(sm.is_elimination, case when r.stage_key is null and r.stage_method is not null then false end)
        as is_elimination,
    coalesce(sm.is_final, case when r.stage_key is null and r.stage_method is not null then false end)
        as is_final
from resolved r
left join stage_map sm on sm.raw_stage = r.stage_key;
