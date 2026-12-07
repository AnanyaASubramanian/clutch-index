-- 00_raw: one row per Cricsheet match file, nested JSON kept as-is.
-- Variables: raw_glob (e.g. data/raw/*/[0-9]*.json), seeds_dir
--
-- Only events listed in seeds/competitions.csv are kept: the IPL and the men's T20 World
-- Cup. The T20I archive also holds bilateral series and qualifiers, which are left out.

create or replace table competitions as
select *
from read_csv(
    getvariable('seeds_dir') || '/competitions.csv',
    header = true,
    columns = {'event_name': 'VARCHAR', 'competition': 'VARCHAR'}
);

create or replace table raw_matches as
select
    regexp_extract(r.filename, '([^/\\]+)[/\\][^/\\]+\.json$', 1) as source,
    regexp_extract(r.filename, '(\d+)\.json$', 1)                 as match_id,
    c.competition,
    r.meta,
    r.info,
    r.innings
from read_json(
    getvariable('raw_glob'),
    columns = {meta: 'JSON', info: 'JSON', innings: 'JSON'},
    filename = true,
    maximum_object_size = 67108864
) r
join competitions c on c.event_name = r.info ->> '$.event.name'
-- The same match can appear in more than one archive. Keep one copy.
qualify row_number() over (partition by match_id order by source) = 1;
