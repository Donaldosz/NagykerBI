{{ config(alias='customer_margin', post_hook="alter table {{ this }} add primary key (partner_code)") }}
-- A customer's margin over the lines fulfilled within the lookup's window (lookup.date_window: the
-- var('lookup_window_months') up to the reference day; storno pairs cancel out), for management and
-- finance:
--   margin_share                 margin ÷ the revenue in the margin (goods with a cost)
--   revenue_outside_margin_huf   the revenue the margin leaves out: shipping, services, goods without a cost

select
    m.partner_code,
    sum(m.revenue_in_margin_huf)                                as revenue_in_margin_huf,
    sum(m.margin_huf)                                           as margin_huf,
    round(sum(m.margin_huf) / nullif(sum(m.revenue_in_margin_huf), 0), 4) as margin_share,
    coalesce(sum(m.net_huf) filter (where not m.in_margin), 0)  as revenue_outside_margin_huf
from {{ ref('fact_margin_line') }} m
join {{ ref('lookup_date_window') }} w on m.fulfilment_date between w.window_from and w.reference_day
group by m.partner_code
