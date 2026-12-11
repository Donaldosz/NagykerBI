-- Append sources arrive as date-range files (e.g. vegszamlak_20261013-20261019.xlsx). Their periods
-- must touch or overlap; a day no loaded file covers is a day whose records are missing. Returns one
-- row per gap. Warn, not error: the missing export may simply not have been made yet.
-- Valid for every source with range files, now and later.

{{ config(severity='warn') }}

with ranges as (
    select
        source_id,
        range_from,
        max(range_to) over (partition by source_id order by range_from, range_to
                            rows between unbounded preceding and 1 preceding) as covered_to
    from {{ source('meta', 'source_file') }}
    where file_kind = 'range'
)

select
    source_id,
    covered_to + 1                                              as gap_from,
    range_from - 1                                              as gap_to
from ranges
where range_from > covered_to + 1
