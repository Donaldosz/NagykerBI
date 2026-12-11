{{ config(post_hook=[
    "alter table {{ this }} add primary key (period_end, partner_code)",
    "alter table {{ this }} add foreign key (customer_key) references {{ ref('dim_customer') }} (customer_key)",
]) }}
-- Customer concentration by revenue (dashboard 3.2): how much of the revenue the largest customers
-- bring. One row per customer and period with revenue in it (not 0): every calendar year the loaded
-- invoice files cover whole, and the last 12 months up to their last day (concentration_periods in
-- dbt/macros/concentration.sql). A purchase is an invoice of core.invoice that is neither a storno
-- nor cancelled by one (a storno pair is left out whole, as in fact_customer_status_month), by
-- fulfilment day, revenue_huf as everywhere.
--   period_end, is_last_12_months   31 Dec of the year, or the last day of the files; the "now" cards
--                  filter is_last_12_months, the trend takes every row
--   customer_key   the partner's version at the period's end (as-was); partner_code for as-is
--   revenue_huf    the customer's revenue in the period
--   revenue_rank, revenue_share_of_total, revenue_cumulative_share, customer_cumulative_share
--                  its place among the period's customers (concentration_table): the top 5's share
--                  is revenue_cumulative_share at revenue_rank 5; the customers bringing 80 % of the
--                  revenue are the smallest revenue_rank whose revenue_cumulative_share is at least 0.8.
-- The margin of the same customers is in mart_margin.fact_customer_margin_concentration_annual
-- (join on period_end and partner_code).

with periods as (
    {{ concentration_periods() }}
),

customer_periods as (
    select p.period_end, p.is_last_12_months, i.partner_code, sum(i.revenue_huf) as revenue_huf
    from periods p
    join {{ ref('invoice') }} i on i.fulfilment_date between p.period_start and p.period_end
    where not i.is_storno and not i.is_cancelled
    group by p.period_end, p.is_last_12_months, i.partner_code
    having sum(i.revenue_huf) <> 0
)

{{ concentration_table('customer_periods', ['revenue_huf'], 'revenue_huf', 'revenue') }}
