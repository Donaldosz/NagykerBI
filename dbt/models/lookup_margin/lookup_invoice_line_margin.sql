{{ config(alias='invoice_line_margin', post_hook="alter table {{ this }} add primary key (invoice_number, line_no)") }}
-- The cost and margin of every revenue line (mart_margin.fact_margin_line), joined by the API to
-- lookup.invoice_line for management and finance only. margin_share = margin ÷ revenue (0.25 = 25 %),
-- only on lines in the margin (goods with a cost).

select
    invoice_number,
    line_no,
    in_margin,
    cost_source,
    unit_cost_huf,
    cost_huf,
    margin_huf,
    round(margin_huf / nullif(revenue_in_margin_huf, 0), 4)     as margin_share
from {{ ref('fact_margin_line') }}
