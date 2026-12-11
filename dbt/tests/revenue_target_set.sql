-- The year of the newest loaded invoice data has a revenue target (seed revenue_target). Measured
-- on the data, not the clock, so a build on old data does not warn. Warn: without a target the
-- pacing dashboard shows revenue and last year only.

{{ config(severity='warn') }}

with newest as (
    select extract(year from {{ source_known_until('vegszamlak') }})::int as year
)

select n.year
from newest n
where n.year is not null
  and not exists (select 1 from {{ ref('revenue_target') }} t where t.year = n.year)
