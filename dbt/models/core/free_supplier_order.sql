-- Open supplier orders not reserved for a customer order, with history (SCD Type 2), from
-- szabad_szr_export: one row per stretch of time in which an item's open quantity stayed the same.
-- Every file is complete, so an item missing from one has nothing open from then on (a version
-- with quantity 0). Only the orders entered in ACTUAL: a lower bound. Not backdated.

{% set tracked = ['quantity'] %}

with observations as (
    select product_code, exported_at, file_id, case when is_present then quantity else 0 end as quantity
    from ({{ snapshot_observations(ref('stg_free_supplier_order'), 'product_code', ['quantity']) }}) o
),

versions as (
    {{ scd2('observations', ['product_code'], ['exported_at', 'file_id'], tracked, backdate=false) }}
)

select
    product_code,
    version_no,
    quantity,
    valid_from,
    valid_to,
    is_current,
    observed_from
from versions
