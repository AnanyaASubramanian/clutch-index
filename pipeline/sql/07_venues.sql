-- 07_venues: one id per ground, whatever Cricsheet calls it.
--
-- Cricsheet's venue names drift: the same ground appears with and without its city
-- ("Wankhede Stadium" / "Wankhede Stadium, Mumbai"), cities change spelling (Bangalore /
-- Bengaluru) and grounds get renamed (Feroz Shah Kotla is now the Arun Jaitley Stadium).
-- Two rules, in order:
--   1. strip_suffix   drop everything after the first comma (the city or district)
--   2. seed_alias     renamed grounds, from seeds/venue_aliases.csv
-- A name that needs neither is 'exact'. Every raw name -> venue mapping is written to
-- reports/venue_mapping.csv for review.
--
-- The Sardar Patel Stadium, Motera was rebuilt as the Narendra Modi Stadium. It is merged,
-- as Cricsheet already files the 2015 games on the old ground under the new name; the pitch
-- rating reads only a venue's last 40 matches, so the old ground's games have aged out.
--
--   venue_map   raw (venue, city) -> venue_id, and the rule that mapped it
--   venues      one row per venue: display name, short name, city, matches, competitions
--               (short names for long ones from seeds/venue_names.csv)
--   matches.venue_id
-- Variables: seeds_dir

create or replace table venue_aliases as
select *
from read_csv(
    getvariable('seeds_dir') || '/venue_aliases.csv',
    header = true,
    columns = {'name': 'VARCHAR', 'venue': 'VARCHAR', 'note': 'VARCHAR'}
);

create or replace table venue_names as
select *
from read_csv(
    getvariable('seeds_dir') || '/venue_names.csv',
    header = true,
    columns = {'venue_id': 'VARCHAR', 'short_name': 'VARCHAR'}
);

create or replace table venue_map as
with raw as (
    select
        venue as raw_venue,
        city  as raw_city,
        count(*)                          as matches,
        min(season)                       as first_season,
        max(season)                       as last_season,
        string_agg(distinct competition, ' ' order by competition) as competitions
    from matches
    where venue is not null
    group by all
),
stripped as (
    select *, trim(regexp_replace(raw_venue, ',.*$', '')) as base_name
    from raw
),
mapped as (
    select
        s.*,
        coalesce(a.venue, s.base_name) as venue,
        case
            when a.venue is not null       then 'seed_alias'
            when s.base_name <> raw_venue  then 'strip_suffix'
            else 'exact'
        end                             as rule,
        a.note                          as alias_note
    from stripped s
    left join venue_aliases a on a.name = s.base_name
)
select
    -- ids are stable slugs of the venue name: 'wankhede-stadium'
    trim(regexp_replace(lower(strip_accents(venue)), '[^a-z0-9]+', '-', 'g'), '-') as venue_id,
    venue,
    raw_venue,
    raw_city,
    rule,
    alias_note,
    matches,
    first_season,
    last_season,
    competitions
from mapped;

-- The venue's city: the most recent non-empty city Cricsheet gave it (Bengaluru, not
-- Bangalore); on a tie, the one in the ground's own name (Navi Mumbai), then the more
-- common spelling.
create or replace table venues as
with city as (
    select venue_id, raw_city as city
    from venue_map
    where raw_city is not null
    qualify row_number() over (
        partition by venue_id
        order by last_season desc, raw_venue like '%, ' || raw_city desc, matches desc, raw_city
    ) = 1
),
comps as (
    -- competitions held there, in seeds/competition_info.csv order
    select venue_id, string_agg(competition, ' ' order by sort_order) as competitions
    from (
        select distinct vm.venue_id, ci.competition, ci.sort_order
        from venue_map vm
        join competition_info ci on list_contains(string_split(vm.competitions, ' '), ci.competition)
    )
    group by 1
)
select
    v.venue_id,
    any_value(v.venue)          as venue,
    coalesce(any_value(n.short_name), any_value(v.venue)) as short_name,
    any_value(c.city)           as city,
    sum(v.matches)::int         as matches,
    min(v.first_season)         as first_season,
    max(v.last_season)          as last_season,
    count(*)::int               as raw_names,
    any_value(k.competitions)   as competitions
from venue_map v
left join city c using (venue_id)
left join venue_names n using (venue_id)
join comps k using (venue_id)
group by v.venue_id;

alter table matches add column venue_id varchar;
update matches m
set venue_id = vm.venue_id
from venue_map vm
where vm.raw_venue = m.venue and vm.raw_city is not distinct from m.city;

create or replace view report_venue_mapping as
select
    vm.venue_id,
    v.venue,
    v.city,
    vm.raw_venue,
    vm.raw_city,
    vm.rule,
    vm.alias_note,
    vm.matches,
    vm.first_season,
    vm.last_season,
    vm.competitions
from venue_map vm
join venues v using (venue_id)
order by v.venue, vm.first_season, vm.raw_venue, vm.raw_city;
