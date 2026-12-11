-- The weighted average purchase cost of each item with history (SCD Type 2), from cikk_export:
-- the cost ACTUAL values its stock at, which moves when goods come in, not when they are sold.
-- Invoice lines carry the same cost, but only on the days an item is sold, so stock values
-- (mart_margin.fact_stock_month_end) read it from here. NULL: never bought (0 in the export);
-- then ACTUAL's fallback is the last purchase price (product_price, price_id -100).
-- A cost, so only mart_margin reads it (bi_margin_reader). Not backdated.

{% set tracked = ['weighted_average_cost'] %}

with observations as (
    select ch.product_code, ch.exported_at, ch.file_id, c.weighted_average_cost
    from {{ ref('product_change') }} ch
    join {{ ref('stg_product') }} c on c.product_code = ch.product_code and c.payload_hash = ch.payload_hash
),

versions as (
    {{ scd2('observations', ['product_code'], ['exported_at', 'file_id'], tracked, backdate=false) }}
)

select
    product_code,
    version_no,
    weighted_average_cost,
    valid_from,
    valid_to,
    is_current,
    observed_from
from versions
