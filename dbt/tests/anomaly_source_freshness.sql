-- Anomaly check: the newest file of a source is older than its limit in the source_freshness seed:
-- range files from the end of the last day they cover, the others from their export time.
-- Measured against var('as_of'), by default the time of the build. A source never loaded does
-- not warn (it has not started). This is also the freshness measure of the evaluation.

{{ config(severity='warn') }}

{%- set as_of = "'" ~ var('as_of') ~ "'::timestamptz" if var('as_of', none) else 'now()' %}

with newest as (
    {{ source_newest_data() }}
)

select n.source_id, n.newest_data, f.max_age_days
from newest n
join {{ ref('source_freshness') }} f on f.source_id = n.source_id
where n.newest_data < {{ as_of }} - make_interval(days => f.max_age_days)
