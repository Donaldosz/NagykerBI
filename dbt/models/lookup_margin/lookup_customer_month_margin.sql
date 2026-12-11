{{ config(alias='customer_month_margin', post_hook="alter table {{ this }} add primary key (partner_code, month)") }}
-- A customer's margin per calendar month, over the months of its revenue chart
-- (lookup.customer_month, macro chart_months), counted as lookup_customer_margin counts it (a storno
-- counts in its own month). Only months with lines in the margin; margin_share = margin ÷ the
-- revenue in the margin.

with months as (
    {{ chart_months(2) }}
)

select
    m.partner_code,
    date_trunc('month', m.fulfilment_date)::date                as month,
    sum(m.revenue_in_margin_huf)                                as revenue_in_margin_huf,
    sum(m.margin_huf)                                           as margin_huf,
    round(sum(m.margin_huf) / nullif(sum(m.revenue_in_margin_huf), 0), 4) as margin_share
from {{ ref('fact_margin_line') }} m
where m.in_margin
  and m.fulfilment_date >= (select min(month) from months)
group by 1, 2
