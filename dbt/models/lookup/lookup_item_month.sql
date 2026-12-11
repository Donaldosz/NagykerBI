{{ config(alias='item_month', post_hook="alter table {{ this }} add primary key (item_code, month)") }}
-- An item's sales per calendar month (macro sold_lines: goods, storno pairs left out), the 12
-- months up to the reference day's month (chart_months; is_partial: that month is not over yet), for
-- the chart on the item page. Every month of an item that sold in any of
-- them, 0 in the others; no rows for an item that did not sell. By the item's code today
-- (product_code): sales under an old code count for it.

with months as (
    {{ chart_months(1) }}
),

sales as (
    select
        l.product_code                                          as item_code,
        date_trunc('month', l.fulfilment_date)::date            as month,
        sum(l.quantity)                                         as quantity,
        sum(l.net_huf)                                          as revenue_huf
    from ({{ sold_lines() }}) l
    where l.fulfilment_date >= (select min(month) from months)
    group by 1, 2
)

select
    i.item_code,
    m.month,
    coalesce(s.quantity, 0)                                     as quantity,
    coalesce(s.revenue_huf, 0)                                  as revenue_huf,
    m.is_partial
from (select distinct item_code from sales) i
cross join months m
left join sales s on s.item_code = i.item_code and s.month = m.month
