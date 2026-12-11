{{ config(alias='item_customer_margin', post_hook="alter table {{ this }} add primary key (item_code, partner_code)") }}
-- The margin each of an item's buyers (lookup.item_customer) brings on it over the same window
-- (lookup.date_window), storno pairs left out as in the buyers' figures; NULL without lines in the
-- margin (no cost).

with margin as (
    select
        m.product_code                                          as item_code,
        m.partner_code,
        sum(m.revenue_in_margin_huf)                            as revenue_in_margin_huf,
        sum(m.margin_huf)                                       as margin_huf
    from {{ ref('fact_margin_line') }} m
    join {{ ref('lookup_date_window') }} w on m.fulfilment_date between w.window_from and w.reference_day
    where m.in_margin
      and not (m.is_storno or m.is_cancelled)
    group by m.product_code, m.partner_code
)

select
    k.item_code,
    k.partner_code,
    m.revenue_in_margin_huf,
    m.margin_huf,
    round(m.margin_huf / nullif(m.revenue_in_margin_huf, 0), 4) as margin_share
from {{ ref('lookup_item_customer') }} k
left join margin m on m.item_code = k.item_code and m.partner_code = k.partner_code
