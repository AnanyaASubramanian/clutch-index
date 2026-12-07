-- 00_raw: one row per Cricsheet match file, nested JSON kept as-is.
-- Variables: raw_glob (e.g. data/raw/*/[0-9]*.json), seeds_dir
--
-- Only T20 matches of events listed in seeds/competitions.csv are kept (the IPL, the men's
-- T20 World Cup and the men's T20 Asia Cup). The T20I archive also holds bilateral series
-- and qualifiers, which are left out. seeds/competition_info.csv and seeds/pools.csv
-- describe each competition; nothing downstream names a competition directly.

create or replace table competitions as
select *
from read_csv(
    getvariable('seeds_dir') || '/competitions.csv',
    header = true,
    columns = {'event_name': 'VARCHAR', 'competition': 'VARCHAR'}
);

create or replace table competition_info as
select *
from read_csv(
    getvariable('seeds_dir') || '/competition_info.csv',
    header = true,
    columns = {
        'competition': 'VARCHAR', 'key': 'VARCHAR', 'label': 'VARCHAR', 'short_label': 'VARCHAR',
        'pool': 'VARCHAR', 'organiser': 'VARCHAR', 'sort_order': 'INTEGER',
        'era_window': 'INTEGER', 'era_history': 'VARCHAR', 'league_stage_label': 'VARCHAR',
        'league_games': 'VARCHAR', 'match_label_prefix': 'VARCHAR', 'super_round': 'VARCHAR'
    }
);

create or replace table pools as
select *
from read_csv(
    getvariable('seeds_dir') || '/pools.csv',
    header = true,
    columns = {
        'pool': 'VARCHAR', 'label': 'VARCHAR', 'short_label': 'VARCHAR', 'sort_order': 'INTEGER',
        'min_innings': 'INTEGER', 'talent_pool': 'VARCHAR'
    }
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
-- "Asia Cup" was a 50-over event in some years; keep the T20 editions only.
where r.info ->> '$.match_type' in ('T20', 'IT20')
-- The same match can appear in more than one archive. Keep one copy.
qualify row_number() over (partition by match_id order by source) = 1;
