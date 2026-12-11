{{ config(alias='item_customer', post_hook="alter table {{ this }} add primary key (item_code, partner_code)") }}
-- Who buys an item (lookup_recent_sales: the goods of the lookup's window, storno
-- pairs left out), in two rankings — by the number of invoices (who orders it again and again: who
-- to call when it is back in stock) and by quantity (who takes the most). The first
-- var('lookup_top_items') of either ranking are here; a rank is NULL outside its list. Revenue
-- would rank one item's buyers almost as quantity does, so it is not a ranking here.
-- The customer's name is not copied here: the API joins lookup.customer.

{%- set top = var('lookup_top_items') %}

with ranked as (
    select
        s.*,
        row_number() over (partition by item_code
                           order by invoice_count desc, quantity desc, partner_code) as by_invoices,
        row_number() over (partition by item_code
                           order by quantity desc, invoice_count desc, partner_code) as by_quantity
    from {{ ref('lookup_recent_sales') }} s
)

select
    item_code,
    partner_code,
    case when by_invoices <= {{ top }} then by_invoices end     as rank_by_invoices,
    case when by_quantity <= {{ top }} then by_quantity end     as rank_by_quantity,
    invoice_count,
    quantity,
    unit,
    revenue_huf,
    last_bought_date,
    last_net_unit_price,
    last_currency
from ranked
where by_invoices <= {{ top }} or by_quantity <= {{ top }}
