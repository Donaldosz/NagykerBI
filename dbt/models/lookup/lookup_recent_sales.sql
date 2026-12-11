{{ config(materialized='ephemeral') }}
-- Who bought what lately: one row per customer and item over the sales (macro sold_lines) fulfilled
-- within the lookup's window (lookup.date_window: the var('lookup_window_months') up to the reference
-- day). Ephemeral: written into the models
-- that rank it, a customer's top items (lookup.customer_top_item) and an item's buyers
-- (lookup.item_customer), so both count the same way. item_code is the item's code today
-- (product_code): what a customer bought under an old code counts for it.
--   last_net_unit_price   net ÷ quantity on the newest line: what they last paid per unit after the
--                         discount, in last_currency

with lines as (
    select l.*
    from ({{ sold_lines() }}) l
    join {{ ref('lookup_date_window') }} w on l.fulfilment_date between w.window_from and w.reference_day
),

totals as (
    select
        partner_code,
        product_code                                            as item_code,
        count(distinct invoice_number)                          as invoice_count,
        sum(quantity)                                           as quantity,
        sum(net_huf)                                            as revenue_huf,
        max(fulfilment_date)                                    as last_bought_date
    from lines
    group by partner_code, product_code
),

last_line as (
    select distinct on (partner_code, product_code)
        partner_code,
        product_code                                            as item_code,
        item_name,
        unit,
        net / quantity                                          as last_net_unit_price,
        currency                                                as last_currency
    from lines
    order by partner_code, product_code, fulfilment_date desc, invoice_number desc, line_no desc
)

select
    t.partner_code,
    t.item_code,
    l.item_name,
    l.unit,
    t.invoice_count,
    t.quantity,
    t.revenue_huf,
    t.last_bought_date,
    l.last_net_unit_price,
    l.last_currency
from totals t
join last_line l on l.partner_code = t.partner_code and l.item_code = t.item_code
