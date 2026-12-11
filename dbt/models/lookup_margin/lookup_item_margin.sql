{{ config(alias='item_margin', post_hook="alter table {{ this }} add primary key (item_code)") }}
-- An item's costs now and its margin over the lookup's window (lookup.date_window), for management
-- and finance. One row per item of lookup.item (a placeholder has no costs); sales under an old code
-- count for the item's code today (product_code).
--   weighted_average_cost, cost_since   the weighted average purchase cost now (core.product_cost),
--                         since when it is so; NULL: never bought
--   last_purchase_price, last_purchase_since   price column -100 now (core.product_price); NULL: none
--   list_margin_share     (list price − cost) ÷ list price, on the cost the margin uses: the weighted
--                         average, else the last purchase price (as core.invoice_line_cost)
--   revenue_in_margin_huf, margin_huf, margin_share   the item's lines in the margin
--                         (mart_margin.fact_margin_line), storno pairs left out as in its sales figures

with cost as (
    select product_code, weighted_average_cost, (valid_from at time zone 'Europe/Budapest')::date as cost_since
    from {{ ref('product_cost') }}
    where is_current
),

price as (
    select
        product_code,
        max(nullif(net_price, 0)) filter (where price_id = -100) as last_purchase_price,
        max((valid_from at time zone 'Europe/Budapest')::date) filter (where price_id = -100 and net_price <> 0)
                                                                as last_purchase_since,
        max(net_price) filter (where price_id = 1)              as list_price_huf
    from {{ ref('product_price') }}
    where is_current and price_id in (-100, 1)
    group by product_code
),

margin as (
    select
        m.product_code                                          as item_code,
        sum(m.revenue_in_margin_huf)                            as revenue_in_margin_huf,
        sum(m.margin_huf)                                       as margin_huf
    from {{ ref('fact_margin_line') }} m
    join {{ ref('lookup_date_window') }} w on m.fulfilment_date between w.window_from and w.reference_day
    where m.in_margin
      and not (m.is_storno or m.is_cancelled)
    group by m.product_code
)

select
    p.product_code                                              as item_code,
    c.weighted_average_cost,
    c.cost_since,
    pr.last_purchase_price,
    pr.last_purchase_since,
    round((pr.list_price_huf - coalesce(c.weighted_average_cost, pr.last_purchase_price))
          / nullif(pr.list_price_huf, 0), 4)                    as list_margin_share,
    m.revenue_in_margin_huf,
    m.margin_huf,
    round(m.margin_huf / nullif(m.revenue_in_margin_huf, 0), 4) as margin_share
from {{ ref('dim_product') }} p
left join cost c on c.product_code = p.product_code
left join price pr on pr.product_code = p.product_code
left join margin m on m.item_code = p.product_code
where p.is_current
  and p.current_product_code = p.product_code
