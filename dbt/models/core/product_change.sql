-- The observations at which an item's content changed (from stg_product_observation): the first
-- observation of every item, then every one whose content differs from the item's previous
-- observation in export time order. The order is decided here, at every build, so files loaded
-- late or out of order still give the right history. is_latest marks each item's current content.
-- Every item model in core reads its contents through here instead of through every observation.
-- Per item, from all its observations: first_seen_at, last_seen_at, and in_latest_full_export
-- (the item is in the newest full file; not being there means it is no longer exported).

with latest_full_file as (
    select file_id
    from {{ ref('stg_product_observation') }}
    where file_kind = 'full'
    order by exported_at desc, file_id desc
    limit 1
),

observations as (
    select
        o.*,
        lag(o.payload_hash) over w                              as previous_hash,
        min(o.exported_at) over (partition by o.product_code)   as first_seen_at,
        max(o.exported_at) over (partition by o.product_code)   as last_seen_at,
        coalesce(bool_or(o.file_id = (select file_id from latest_full_file))
                 over (partition by o.product_code), false)     as in_latest_full_export
    from {{ ref('stg_product_observation') }} o
    window w as (partition by o.product_code order by o.exported_at, o.file_id)
)

select
    product_code,
    payload_hash,
    file_id,
    file_kind,
    exported_at,
    previous_hash is null                                       as is_first,
    row_number() over (partition by product_code order by exported_at desc, file_id desc) = 1 as is_latest,
    first_seen_at,
    last_seen_at,
    in_latest_full_export
from observations
where previous_hash is distinct from payload_hash
