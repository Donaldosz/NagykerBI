-- Anomaly check: a list price (price columns 1 … 10, not sale prices or costs) that moves more
-- than var('price_jump_max_ratio') up or down from its previous version. Often right (a new
-- supplier price list), sometimes a typo or a wrong currency: worth a look.

{{ config(severity='warn') }}

with versions as (
    select
        product_code,
        price_id,
        valid_from,
        net_price,
        lag(net_price) over (partition by product_code, price_id order by valid_from) as previous_price
    from {{ ref('product_price') }}
    where price_id > 0
)

select product_code, price_id, valid_from, previous_price, net_price
from versions
where previous_price > 0
  and abs(net_price / previous_price - 1) > {{ var('price_jump_max_ratio') }}
