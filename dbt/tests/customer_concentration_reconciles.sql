-- Every period of the customer concentration tables (dashboard 3.2) holds exactly its invoices: the
-- revenue of mart.fact_customer_concentration_annual is fact_invoice's, the margin of
-- mart_margin.fact_customer_margin_concentration_annual is fact_margin_line's (lines in the margin),
-- storno pairs left out on both sides. An invoice missing, counted twice or put in the wrong period
-- shows here.

with periods as (
    {{ concentration_periods() }}
),

totals as (
    select
        p.period_end,
        (select coalesce(sum(t.revenue_huf), 0) from {{ ref('fact_customer_concentration_annual') }} t
         where t.period_end = p.period_end)                                       as table_revenue_huf,
        (select coalesce(sum(f.revenue_huf), 0) from {{ ref('fact_invoice') }} f
         where not f.is_storno and not f.is_cancelled
           and f.fulfilment_date between p.period_start and p.period_end)         as invoices_revenue_huf,
        (select coalesce(sum(t.margin_huf), 0) from {{ ref('fact_customer_margin_concentration_annual') }} t
         where t.period_end = p.period_end)                                       as table_margin_huf,
        (select coalesce(sum(m.margin_huf), 0) from {{ ref('fact_margin_line') }} m
         where m.in_margin and not (m.is_storno or m.is_cancelled)
           and m.fulfilment_date between p.period_start and p.period_end)         as lines_margin_huf
    from periods p
)

select *
from totals
where (table_revenue_huf, table_margin_huf) is distinct from (invoices_revenue_huf, lines_margin_huf)
