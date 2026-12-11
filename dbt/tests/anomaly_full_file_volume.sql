-- Anomaly check: a full file with far fewer records than the previous full file of its source
-- (fewer than var('full_file_min_ratio') of it). A full file is the complete state, so a drop
-- usually means a cut or wrongly filtered export, not a real change. Valid for every source but
-- those in var('full_file_volume_exempt'): complete lists of open items (open supplier orders),
-- which shrink whenever items arrive.

{{ config(severity='warn') }}

with full_files as (
    select
        source_id,
        file_id,
        file_name,
        exported_at,
        record_count,
        lag(record_count) over (partition by source_id order by exported_at, file_id) as previous_count
    from {{ source('meta', 'source_file') }}
    where file_kind = 'full'
      and source_id not in ('{{ var("full_file_volume_exempt") | join("', '") }}')
)

select source_id, file_id, file_name, record_count, previous_count
from full_files
where record_count < previous_count * {{ var('full_file_min_ratio') }}
