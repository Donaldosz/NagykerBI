-- Every row of mart.fact_customer_status_month holds exactly the purchases fact_invoice has in its
-- two windows: the same revenue and number of invoices (storno pairs left out on both sides). A
-- customer missing, counted twice or put in the wrong window shows here. The windows are worked out
-- here from period_end alone (window_start), not as the model counts them, so the closed months'
-- running sums are checked against the same rule as the newest row.

{%- set window = var('status_window_months') %}

with model as (
    select period_end,
           sum(revenue_12m) as revenue_12m, sum(revenue_prev_12m) as revenue_prev_12m,
           sum(invoice_count_12m) as invoice_count_12m, sum(invoice_count_prev_12m) as invoice_count_prev_12m
    from {{ ref('fact_customer_status_month') }}
    group by period_end
),

windows as (
    select period_end, {{ window_start('period_end', window) }} as window_from
    from model
),

invoices as (
    select w.period_end,
           coalesce(sum(f.revenue_huf) filter (where f.fulfilment_date >= w.window_from), 0) as revenue_12m,
           coalesce(sum(f.revenue_huf) filter (where f.fulfilment_date < w.window_from), 0)  as revenue_prev_12m,
           count(f.invoice_number) filter (where f.fulfilment_date >= w.window_from)         as invoice_count_12m,
           count(f.invoice_number) filter (where f.fulfilment_date < w.window_from)          as invoice_count_prev_12m
    from windows w
    left join {{ ref('fact_invoice') }} f
           on not f.is_storno and not f.is_cancelled
          and f.fulfilment_date between {{ window_start('w.window_from - 1', window) }} and w.period_end
    group by w.period_end
)

select m.period_end,
       m.revenue_12m, i.revenue_12m as invoices_revenue_12m,
       m.revenue_prev_12m, i.revenue_prev_12m as invoices_revenue_prev_12m,
       m.invoice_count_12m, i.invoice_count_12m as invoices_count_12m,
       m.invoice_count_prev_12m, i.invoice_count_prev_12m as invoices_count_prev_12m
from model m
join invoices i using (period_end)
where (m.revenue_12m, m.revenue_prev_12m, m.invoice_count_12m, m.invoice_count_prev_12m)
      is distinct from (i.revenue_12m, i.revenue_prev_12m, i.invoice_count_12m, i.invoice_count_prev_12m)
