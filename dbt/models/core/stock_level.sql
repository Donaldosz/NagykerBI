-- Stock on hand with history (SCD Type 2), from keszlet_export: one row per stretch of time in
-- which an item's stock stayed the same. A new version starts when the quantity changes, or when
-- the item is missing from a full file (is_tracked false: no longer exported, its stock unknown
-- from then on) or comes back. Each file is the stock at the end of the day it was exported, so a
-- day's stock is the version valid at the end of that day (a file exported after midnight counts
-- for the next day). Repeated unchanged files add nothing: about 250 changes a day become rows,
-- not the 8 000 lines of every file.
-- Not backdated: the stock is known from the first file that has the item. Files loaded late or
-- out of order still give the right history: the order is decided at every build.

{% set tracked = ['is_tracked', 'quantity'] %}

with observations as (
    select product_code, exported_at, file_id, is_present as is_tracked, quantity
    from ({{ snapshot_observations(ref('stg_stock'), 'product_code', ['quantity']) }}) o
),

versions as (
    {{ scd2('observations', ['product_code'], ['exported_at', 'file_id'], tracked, backdate=false) }}
)

select
    product_code,
    version_no,
    is_tracked,
    quantity,
    valid_from,
    valid_to,
    is_current,
    observed_from
from versions
