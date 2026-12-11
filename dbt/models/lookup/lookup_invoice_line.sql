{{ config(alias='invoice_line', post_hook="alter table {{ this }} add primary key (invoice_number, line_no)") }}
-- The lines of every invoice, without costs (those are in lookup_margin.invoice_line_margin).
-- unit_price is before the discount; net is what the line came to. item_code as invoiced;
-- product_code the item's code today, which the item page knows (another one after a rename).

select
    invoice_number,
    line_no,
    item_code,
    product_code,
    item_name,
    line_type,
    quantity,
    unit,
    unit_price,
    list_unit_price,
    discount_pct,
    net,
    currency,
    delivery_note_number
from {{ ref('fact_invoice_line') }}
