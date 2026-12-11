-- Anomaly check: a range file (e.g. vegszamlak_<from>-<to>.xlsx) with far fewer records per day
-- covered than usual: fewer than var('range_file_min_ratio') of the median of the previous
-- var('range_file_history') files of its source. Only files covering at least
-- var('range_file_min_days') days are compared (a single quiet day is normal), and only once
-- var('range_file_min_history') earlier such files exist. Valid for every source with range files.

{{ config(severity='warn') }}

with files as (
    select
        source_id,
        file_id,
        file_name,
        range_from,
        range_to,
        exported_at,
        record_count,
        record_count::numeric / (range_to - range_from + 1)     as per_day
    from {{ source('meta', 'source_file') }}
    where file_kind = 'range' and range_to - range_from + 1 >= {{ var('range_file_min_days') }}
),

compared as (
    select f.*, usual.median_per_day, usual.files
    from files f
    cross join lateral (
        select percentile_cont(0.5) within group (order by p.per_day) as median_per_day, count(*) as files
        from (
            select per_day
            from files p
            where p.source_id = f.source_id
              and (p.range_to, p.exported_at, p.file_id) < (f.range_to, f.exported_at, f.file_id)
            order by p.range_to desc, p.exported_at desc, p.file_id desc
            limit {{ var('range_file_history') }}
        ) p
    ) usual
)

select source_id, file_id, file_name, range_from, range_to, record_count,
       round(per_day, 1) as per_day, round(median_per_day::numeric, 1) as usual_per_day
from compared
where files >= {{ var('range_file_min_history') }}
  and per_day < median_per_day * {{ var('range_file_min_ratio') }}
