-- 08_pitch: the scoring environment going into each match: the era, and the venue.
--
--   match_era      average first-innings total of recent matches in the competition
--   pitch_history  per completed match: how it scored relative to its era
--   match_pitch    per match: the venue's par score, label and (after the fact) conditions
--   pitch_cutoffs  the tercile cutoffs behind the Flat / Balanced / Bowler-friendly labels
--   venue_ratings  each venue's rating today (as it would go into its next match)
--
-- Everything that describes a match before it starts uses only matches played on an
-- EARLIER date, so nothing from the day being predicted leaks in.

-- Era: average first-innings total of the previous N completed, full-length matches in
-- the competitions listed in the match's era_history (seeds/competition_info.csv; usually
-- just its own), using only matches played on an EARLIER date, so a model never sees
-- results from the day it is predicting.
--   IPL  N = 60, about one season.
--   T20 World Cup  N = 20. World Cups come every two years or so, and conditions change between
--        them (slow pitches in 2024, record scoring in 2026), so a short window tracks
--        each tournament once it is under way. 20 gave the smallest season-by-season
--        bias of the windows tried (15-60).
--   Asia Cup T20  N = 20, from T20 World Cup and Asia Cup games together: there are only
--        a few Asia Cup T20s, years apart, so on their own they'd be stale or missing.
--        World Cup eras don't read Asia Cup games, so their numbers are unchanged.
-- Before 20 matches of history exist (the start of IPL 2008 and the 2007 World Cup), the
-- average is padded toward a 160-run prior.
-- era_wpo is the same window's wickets per over (both innings), for the venue's wicket rate.
create or replace table match_era as
with window_size as (
    select competition, era_window as n_matches, unnest(string_split(era_history, ' ')) as source
    from competition_info
),
match_totals as (
    select match_id, sum(wickets) as wickets, sum(legal_balls) as legal_balls
    from innings
    where not is_super_over
    group by 1
),
completed_first_innings as (
    select m.match_id, m.competition, m.match_date, m.inn1_runs, t.wickets, t.legal_balls
    from matches m
    join match_totals t using (match_id)
    where not m.is_excluded and not m.overs_reduced and m.scheduled_overs = 20
),
history as (
    select m.match_id, f.inn1_runs, f.wickets, f.legal_balls
    from matches m
    join window_size w using (competition)
    join completed_first_innings f
      on f.competition = w.source and f.match_date < m.match_date
    qualify row_number() over (
        partition by m.match_id order by f.match_date desc, f.match_id desc
    ) <= any_value(w.n_matches) over (partition by m.match_id)
),
totals as (
    select match_id, count(*) as n, sum(inn1_runs) as total,
           6.0 * sum(wickets) / sum(legal_balls) as wpo
    from history group by 1
)
select
    m.match_id,
    m.competition,
    m.match_date,
    coalesce(t.n, 0)::int as era_matches,
    (coalesce(t.total, 0) + 160.0 * greatest(0, 20 - coalesce(t.n, 0)))
        / (coalesce(t.n, 0) + greatest(0, 20 - coalesce(t.n, 0))) as era_par,
    coalesce(t.wpo, 0.32) as era_wpo
from matches m
left join totals t using (match_id);

-- Venue par.
-- Each completed, full-length match says how freely runs came at the ground: its run rate
-- over both innings, as a share of what its era expects (era_par / 20 an over). Dividing by
-- the era takes out the rise in scoring (Impact Player seasons score higher) and the
-- difference between competitions, so IPL and World Cup games at one ground pool together.
--
-- Going into a match, the venue's factor is the average of its last 40 such matches,
-- played on earlier dates, shrunk toward 1 (the competition average):
--     factor = 1 + n / (n + 15) x (average - 1)
-- so a ground with 15 matches of history is trusted halfway. 15 is the credibility constant
-- for this measure (within-ground variance / between-ground variance, 2008-2026), and
-- 40 matches with 15 predicted next matches' first-innings totals best of the windows
-- (10-60, all history) and constants (5-50) tried.
--
-- Why both innings and not just first-innings totals: a ground's first-innings totals
-- swing by about 33 runs from match to match against only about 5 between grounds, so
-- they predict the next first-innings total poorly. The run rate over both innings uses
-- twice the balls and predicted it about 2.5 times better (R^2 1.6% against 0.6%). The
-- result is still a first-innings par: par_score = era_par x factor.
--
-- Wickets per over get the same treatment against the era's wicket rate (constant 24).
create or replace table pitch_history as
with totals as (
    select match_id, sum(runs) as runs, sum(wickets) as wickets, sum(legal_balls) as legal_balls
    from innings
    where not is_super_over
    group by 1
)
select
    m.match_id,
    m.venue_id,
    m.match_date,
    m.competition,
    m.inn1_runs,
    6.0 * t.runs / t.legal_balls                           as rpo,
    6.0 * t.wickets / t.legal_balls                        as wpo,
    (120.0 * t.runs / t.legal_balls) / e.era_par           as run_ratio,
    (6.0 * t.wickets / t.legal_balls) / e.era_wpo          as wicket_ratio,
    m.inn1_runs / e.era_par                                as inn1_ratio
from matches m
join totals t using (match_id)
join match_era e using (match_id)
where not m.is_excluded and not m.overs_reduced and m.scheduled_overs = 20
  and m.venue_id is not null and t.legal_balls > 0;

create or replace table match_pitch as
with prior as (
    select m.match_id, h.run_ratio, h.wicket_ratio, h.inn1_runs, h.inn1_ratio
    from matches m
    join pitch_history h
      on h.venue_id = m.venue_id and h.match_date < m.match_date
    qualify row_number() over (
        partition by m.match_id order by h.match_date desc, h.match_id desc
    ) <= 40
),
agg as (
    select
        match_id,
        count(*)::int        as venue_prior_matches,
        avg(run_ratio)       as run_ratio,
        avg(wicket_ratio)    as wicket_ratio,
        avg(inn1_runs)       as avg_inn1_runs,
        avg(inn1_ratio)      as inn1_ratio
    from prior
    group by 1
),
rated as (
    select
        m.match_id,
        m.venue_id,
        m.competition,
        m.season,
        m.match_date,
        m.is_excluded,
        e.era_par,
        e.era_wpo,
        coalesce(a.venue_prior_matches, 0)                       as venue_prior_matches,
        a.avg_inn1_runs                                          as venue_avg_inn1_runs,
        1 + coalesce(a.venue_prior_matches / (a.venue_prior_matches + 15.0)
                     * (a.run_ratio - 1), 0)                     as venue_factor,
        1 + coalesce(a.venue_prior_matches / (a.venue_prior_matches + 24.0)
                     * (a.wicket_ratio - 1), 0)                  as venue_wicket_factor
    from matches m
    join match_era e using (match_id)
    left join agg a using (match_id)
)
select
    r.*,
    -- par score: the first-innings total to expect at this ground in this era
    r.era_par * r.venue_factor                                   as par_score,
    -- the same, at a fixed 160-run scoring level, comparable across eras and competitions
    160.0 * r.venue_factor                                       as era_adjusted_par,
    r.era_par * r.venue_factor / 20                              as par_rpo,
    r.era_wpo * r.venue_wicket_factor                            as par_wpo,
    -- After the fact, for analysis only (never a model input): how the match actually
    -- played against the ground's par, in runs per over over both innings.
    h.rpo                                                        as match_rpo,
    h.wpo                                                        as match_wpo,
    h.rpo - r.era_par * r.venue_factor / 20                      as conditions
from rated r
left join pitch_history h using (match_id);

-- Labels: terciles of the venue factor over all completed matches, so a third of matches
-- were played on each kind of pitch. The cutoffs use every match's pre-match rating; the
-- labels are for grouping and display, and no model reads them.
create or replace table pitch_cutoffs as
select
    quantile_cont(venue_factor, 1 / 3) as bowler_friendly_below,
    quantile_cont(venue_factor, 2 / 3) as flat_above
from match_pitch
where not is_excluded;

create or replace macro pitch_label(factor) as (
    select case
        when factor > flat_above then 'flat'
        when factor < bowler_friendly_below then 'bowler_friendly'
        else 'balanced'
    end
    from pitch_cutoffs
);

alter table match_pitch add column pitch varchar;
update match_pitch set pitch = pitch_label(venue_factor);

-- Each venue as it stands today: the rating its next match would get.
create or replace table venue_ratings as
with recent as (
    select *
    from pitch_history
    qualify row_number() over (
        partition by venue_id order by match_date desc, match_id desc
    ) <= 40
),
rating as (
    select
        venue_id,
        count(*)            as n,
        avg(run_ratio)      as run_ratio,
        avg(wicket_ratio)   as wicket_ratio
    from recent
    group by 1
),
career as (
    select
        venue_id,
        count(*)::int                                  as rated_matches,
        avg(inn1_runs)                                 as avg_inn1_runs,
        160.0 * avg(inn1_ratio)                        as era_adjusted_avg_inn1,
        avg(rpo)                                       as avg_rpo,
        avg(wpo)                                       as avg_wpo
    from pitch_history
    group by 1
)
select
    v.venue_id,
    v.venue,
    v.short_name,
    v.city,
    v.competitions,
    v.first_season,
    v.last_season,
    v.matches,
    c.rated_matches,
    1 + r.n / (r.n + 15.0) * (r.run_ratio - 1)        as venue_factor,
    160.0 * (1 + r.n / (r.n + 15.0) * (r.run_ratio - 1)) as era_adjusted_par,
    1 + r.n / (r.n + 24.0) * (r.wicket_ratio - 1)     as venue_wicket_factor,
    pitch_label(1 + r.n / (r.n + 15.0) * (r.run_ratio - 1)) as pitch,
    c.avg_inn1_runs,
    c.era_adjusted_avg_inn1,
    c.avg_rpo,
    c.avg_wpo
from venues v
join rating r using (venue_id)
join career c using (venue_id);

create or replace view report_venue_ratings as
select
    row_number() over (order by era_adjusted_par desc, venue) as rank,
    venue, city, pitch,
    round(era_adjusted_par, 1)        as era_adjusted_par,
    round(100 * (venue_factor - 1), 1) as vs_average_pct,
    round(100 * (venue_wicket_factor - 1), 1) as wickets_vs_average_pct,
    matches,
    rated_matches,
    round(avg_inn1_runs, 1)           as avg_inn1_runs,
    round(era_adjusted_avg_inn1, 1)   as era_adjusted_avg_inn1,
    round(avg_rpo, 2)                 as avg_rpo,
    round(avg_wpo, 3)                 as avg_wpo,
    first_season, last_season, competitions, venue_id
from venue_ratings
order by rank;
