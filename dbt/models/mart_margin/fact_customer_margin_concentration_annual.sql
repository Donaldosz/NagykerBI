{{ config(post_hook=[
    "alter table {{ this }} add primary key (period_end, partner_code)",
    "alter table {{ this }} add foreign key (customer_key) references {{ ref('dim_customer') }} (customer_key)",
]) }}
-- Customer concentration by margin (dashboard 3.2): how much of the margin the largest customers
-- bring. The periods of mart.fact_customer_concentration_annual (concentration_periods); one row per
-- customer and period with goods lines in the margin (fact_margin_line.in_margin), storno pairs
-- left out, by fulfilment day.
--   margin_huf, revenue_in_margin_huf   the customer's margin, and the revenue of those lines: the
--                  customer's margin % = margin_huf / revenue_in_margin_huf
--   margin_rank, margin_share_of_total, margin_cumulative_share, customer_cumulative_share
--                  its place among the period's customers by margin (concentration_table). A
--                  customer below cost ranks last with a negative share, so the cumulative share
--                  passes 1 before it comes back to exactly 1 at the last customer: the customers
--                  above them bring more than the whole margin.
-- The revenue ranks are in the revenue table: join on period_end and partner_code (for the margin
-- of the largest customers by revenue, or a margin % column on the top 20).

with periods as (
    {{ concentration_periods() }}
),

customer_periods as (
    select p.period_end, p.is_last_12_months, m.partner_code,
           sum(m.margin_huf)                                         as margin_huf,
           sum(m.revenue_in_margin_huf)                              as revenue_in_margin_huf
    from periods p
    join {{ ref('fact_margin_line') }} m on m.fulfilment_date between p.period_start and p.period_end
    where m.in_margin and not (m.is_storno or m.is_cancelled)
    group by p.period_end, p.is_last_12_months, m.partner_code
)

{{ concentration_table('customer_periods', ['margin_huf', 'revenue_in_margin_huf'], 'margin_huf', 'margin') }}
