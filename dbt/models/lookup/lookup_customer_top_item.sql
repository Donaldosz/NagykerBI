{{ config(alias='customer_top_item', post_hook="alter table {{ this }} add primary key (partner_code, item_code)") }}
-- What a customer usually buys (lookup_recent_sales: the goods of the lookup's window, storno
-- pairs left out), in two rankings — by the number of invoices the item was on (what they
-- order again and again) and by revenue (what they spend on). The first var('lookup_top_items') of
-- either ranking are here; a rank is NULL when the item is not among the first of that ranking.
-- Stock is not copied here: the API joins lookup.item.

{%- set top = var('lookup_top_items') %}

with ranked as (
    select
        s.*,
        row_number() over (partition by partner_code
                           order by invoice_count desc, revenue_huf desc, item_code) as by_invoices,
        row_number() over (partition by partner_code
                           order by revenue_huf desc, invoice_count desc, item_code) as by_revenue
    from {{ ref('lookup_recent_sales') }} s
)

select
    partner_code,
    item_code,
    item_name,
    case when by_invoices <= {{ top }} then by_invoices end     as rank_by_invoices,
    case when by_revenue <= {{ top }} then by_revenue end       as rank_by_revenue,
    invoice_count,
    quantity,
    unit,
    revenue_huf,
    last_bought_date,
    last_net_unit_price,
    last_currency
from ranked
where by_invoices <= {{ top }} or by_revenue <= {{ top }}
