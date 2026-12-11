{{ config(alias='freshness', post_hook="alter table {{ this }} add primary key (source_id)") }}
-- How fresh each source is, for the lookup to say "as of …" and to warn about old data: the newest
-- data of every loaded source (range files to the end of the last day they cover, the others from
-- their export time) and the age the source_freshness seed allows. The API compares it with the
-- time of the request (the same rule as the anomaly_source_freshness check). known_until: for a
-- source of range files, the last day they cover — the day the pages show for it.

with newest as (
    {{ source_newest_data() }}
)

select
    n.source_id,
    n.newest_data,
    n.known_until,
    f.max_age_days
from newest n
left join {{ ref('source_freshness') }} f on f.source_id = n.source_id
