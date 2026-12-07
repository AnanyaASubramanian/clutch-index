-- 05_matches_and_balls: final modeling tables.
--
--   matches        one row per match: stage, result, rain flags, exclusion
--   innings_scope  for each regulation innings: the innings length/target in force, and
--                  the first legal ball from which win probability is well defined
--   balls          one row per delivery with pre-ball game state and the scope flag
--
-- Principle: a ball is in win-probability scope only if we know the innings length
-- (and, in a chase, the target) that applied when it was bowled.
-- Variables: seeds_dir

create or replace table dl_revisions as
select *
from read_csv(
    getvariable('seeds_dir') || '/dl_revisions.csv',
    header = true,
    columns = {
        'match_id': 'VARCHAR', 'innings_no': 'INTEGER',
        'revised_at_legal_ball': 'INTEGER', 'note': 'VARCHAR'
    }
);

create or replace table matches as
with inn1 as (select * from innings where innings_no = 1 and not is_super_over),
     inn2 as (select * from innings where innings_no = 2 and not is_super_over),
joined as (
    select
        mi.*,
        mi.scheduled_overs * mi.balls_per_over as scheduled_balls,
        i1.batting_team                        as team_batting_first,
        i2.batting_team                        as team_batting_second,
        i1.runs                                as inn1_runs,
        i1.wickets                             as inn1_wickets,
        i1.legal_balls                         as inn1_legal_balls,
        i1.overs_started                       as inn1_overs_started,
        i1.all_out                             as inn1_all_out,
        i2.runs                                as inn2_runs,
        i2.wickets                             as inn2_wickets,
        i2.target_runs,
        i2.target_balls
    from match_info mi
    left join inn1 i1 using (match_id)
    left join inn2 i2 using (match_id)
)
select
    * exclude (outcome_winner, super_over_winner),
    coalesce(outcome_winner, super_over_winner) as winner,
    case
        when outcome_result = 'no result' then 'no_result'
        when outcome_result = 'tie'       then 'tie'
        when outcome_winner is not null   then 'win'
        else 'other'
    end                                          as result_type,
    super_over_winner is not null                as decided_by_super_over,
    -- A rain rule (Duckworth-Lewis(-Stern) or VJD) set or changed the target.
    coalesce(outcome_method in ('D/L', 'DLS', 'VJD'), false) as dl_affected,
    -- Any shortening of the match, including pre-match reductions with no rain rule.
    coalesce(target_balls < scheduled_balls, false)
        -- Judged on overs started, not legal balls, so a miscounted over isn't mistaken for rain.
        or (not coalesce(inn1_all_out, true) and inn1_overs_started < scheduled_overs)
                                                 as overs_reduced,
    case
        when outcome_result = 'no result' then 'no_result'
        when team_batting_second is null  then 'incomplete'
        when outcome_method = 'Awarded'   then 'awarded'
        -- Qualifying-round games filed under a main event (seeds/match_stage_overrides.csv).
        -- Qualifiers with their own event name are never loaded, so these go too.
        when stage = 'qualifier'          then 'qualifier'
    end                                          as exclusion_reason,
    exclusion_reason is not null                 as is_excluded
from joined;

create or replace table innings_scope as
with m as (
    select
        m.*,
        -- Revision before the chase began: the first innings batted exactly the chase's
        -- allotment, so the cut happened before or during the first innings.
        (not m.inn1_all_out and m.inn1_legal_balls = m.target_balls) as chase_set_before_start
    from matches m
),
inn as (
    select m.*, n.innings_no
    from m, (values (1), (2)) as n(innings_no)
),
decided as (
    select
        inn.match_id,
        inn.innings_no,
        inn.dl_affected,
        inn.overs_reduced,
        r.revised_at_legal_ball as override_ball,
        r.note                  as override_note,
        case
            when inn.is_excluded then null

            -- Normal, full-length match.
            when not inn.overs_reduced then inn.scheduled_balls

            -- Reduced before the start (no rain rule needed): both innings at the reduced length.
            when not inn.dl_affected then inn.target_balls

            -- Rain-rule matches, first innings.
            when inn.innings_no = 1 and (inn.inn1_all_out or inn.inn1_overs_started >= inn.scheduled_overs)
                then inn.scheduled_balls       -- first innings ran its full course
            when inn.innings_no = 1 and r.match_id is not null
                then inn.inn1_legal_balls      -- cut short; length after the cut

            -- Rain-rule matches, the chase: always against the revised target.
            when inn.innings_no = 2 and (inn.chase_set_before_start or r.match_id is not null)
                then inn.target_balls
        end as scheduled_balls,
        case
            when inn.is_excluded then null
            when not inn.overs_reduced or not inn.dl_affected then 0
            when inn.innings_no = 1 and (inn.inn1_all_out or inn.inn1_overs_started >= inn.scheduled_overs)
                then 0
            when inn.innings_no = 2 and inn.chase_set_before_start then 0
            else r.revised_at_legal_ball                       -- null => not in scope
        end as scope_from_legal_ball,
        case
            when inn.is_excluded then 'excluded_match'
            when not inn.overs_reduced then 'full_length'
            when not inn.dl_affected then 'reduced_before_start'
            when inn.innings_no = 1 and (inn.inn1_all_out or inn.inn1_overs_started >= inn.scheduled_overs)
                then 'first_innings_unaffected'
            when inn.innings_no = 2 and inn.chase_set_before_start then 'chase_target_set_before_start'
            when r.match_id is not null then 'revision_point_from_seed'
            else 'revision_point_unknown'
        end as scope_rule
    from inn
    left join dl_revisions r using (match_id, innings_no)
)
select
    d.*,
    case when d.innings_no = 2 and d.scheduled_balls is not null then m.target_runs end as target_runs
from decided d
join matches m using (match_id);

create or replace table balls as
with state as (
    select
        d.*,
        coalesce(sum(d.runs_total) over w, 0)::int            as score_before,
        coalesce(sum(d.is_legal::int) over w, 0)::int         as legal_balls_before,
        coalesce(sum(x.wickets) over w, 0)::int               as wickets_before,
        coalesce(x.wickets, 0)::int                           as wickets_on_ball
    from deliveries d
    left join (
        select match_id, innings_no, ball_seq, count(*) filter (where counts_as_wicket) as wickets
        from dismissals group by all
    ) x using (match_id, innings_no, ball_seq)
    window w as (
        partition by d.match_id, d.innings_no
        order by d.ball_seq
        rows between unbounded preceding and 1 preceding
    )
)
select
    s.*,
    m.competition,
    m.season,
    m.match_date,
    m.stage,
    m.is_elimination,
    m.is_final,
    m.dl_affected,
    m.overs_reduced,
    case when s.batting_team = m.team1 then m.team2 else m.team1 end as bowling_team,
    sc.scheduled_balls,
    sc.target_runs,
    sc.scheduled_balls - s.legal_balls_before                         as balls_remaining_before,
    sc.target_runs - s.score_before                                   as runs_needed_before,
    -- Final result from the batting side's point of view (regulation ties = 0.5).
    case
        when m.result_type = 'tie' then 0.5
        when m.result_type = 'win' then (m.winner = s.batting_team)::int::double
    end                                                               as batting_team_result,
    coalesce(
        not s.is_super_over
        and sc.scope_from_legal_ball is not null
        and s.legal_balls_before >= sc.scope_from_legal_ball,
        false
    )                                                                 as in_wp_scope,
    case
        when m.is_excluded then 'excluded_match'
        when s.is_super_over then 'super_over'
        when sc.scope_from_legal_ball is null then 'rain_revision_point_unknown'
        when s.legal_balls_before < sc.scope_from_legal_ball then 'before_rain_revision'
        else 'in_scope'
    end                                                               as scope_status
from state s
join matches m using (match_id)
left join innings_scope sc on sc.match_id = s.match_id and sc.innings_no = s.innings_no;
