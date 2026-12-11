{{ config(alias='customer_month', post_hook="alter table {{ this }} add primary key (partner_code, month)") }}
-- A customer's revenue per calendar month, the 24 months up to the reference day's month
-- (chart_months; is_partial: that month is not over yet): the chart compares each of the last 12
-- months with the same month a year earlier. revenue_huf of mart.fact_invoice by fulfilment
-- month (every line but the advance deduction; a storno invoice counts in its own month), the same
-- revenue as the status strip of the customer page. Every month of a customer with revenue in any
-- of them, 0 in the others.

with months as (
    {{ chart_months(2) }}
),

revenue as (
    select
        f.partner_code,
        date_trunc('month', f.fulfilment_date)::date            as month,
        sum(f.revenue_huf)                                      as revenue_huf
    from {{ ref('fact_invoice') }} f
    where f.fulfilment_date >= (select min(month) from months)
    group by 1, 2
)

select
    c.partner_code,
    m.month,
    coalesce(r.revenue_huf, 0)                                  as revenue_huf,
    m.is_partial
from (select distinct partner_code from revenue) c
cross join months m
left join revenue r on r.partner_code = c.partner_code and r.month = m.month
