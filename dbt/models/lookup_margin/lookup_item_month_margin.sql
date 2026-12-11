{{ config(alias='item_month_margin', post_hook="alter table {{ this }} add primary key (item_code, month)") }}
-- An item's margin per calendar month, over the months of its sales chart (lookup.item_month,
-- macro chart_months), storno pairs left out as in its sales figures. Only months with lines in the
-- margin; margin_share = margin ÷ the revenue in the margin. By the item's code today (product_code).

with months as (
    {{ chart_months(1) }}
)

select
    m.product_code                                              as item_code,
    date_trunc('month', m.fulfilment_date)::date                as month,
    sum(m.revenue_in_margin_huf)                                as revenue_in_margin_huf,
    sum(m.margin_huf)                                           as margin_huf,
    round(sum(m.margin_huf) / nullif(sum(m.revenue_in_margin_huf), 0), 4) as margin_share
from {{ ref('fact_margin_line') }} m
where m.in_margin
  and not (m.is_storno or m.is_cancelled)
  and m.fulfilment_date >= (select min(month) from months)
group by 1, 2
