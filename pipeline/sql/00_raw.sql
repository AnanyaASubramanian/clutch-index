-- 00_raw: one row per Cricsheet match file, nested JSON kept as-is.
-- Variables: raw_glob (e.g. data/raw/*/[0-9]*.json)

create or replace table raw_matches as
select
    regexp_extract(filename, '([^/\\]+)[/\\][^/\\]+\.json$', 1) as source,
    regexp_extract(filename, '(\d+)\.json$', 1)                 as match_id,
    meta,
    info,
    innings
from read_json(
    getvariable('raw_glob'),
    columns = {meta: 'JSON', info: 'JSON', innings: 'JSON'},
    filename = true,
    maximum_object_size = 67108864
)
-- The same match can appear in more than one archive (e.g. a T20 World Cup game is
-- also a T20I). Keep one copy.
qualify row_number() over (partition by match_id order by source) = 1;
