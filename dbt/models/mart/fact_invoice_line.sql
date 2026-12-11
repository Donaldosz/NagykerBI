{{ config(post_hook=[
    "alter table {{ this }} add primary key (invoice_number, line_no)",
    "alter table {{ this }} add foreign key (invoice_number) references {{ ref('fact_invoice') }} (invoice_number)",
    "alter table {{ this }} add foreign key (customer_key) references {{ ref('dim_customer') }} (customer_key)",
    "alter table {{ this }} add foreign key (fulfilment_date) references {{ ref('dim_date') }} (date_day)",
    "alter table {{ this }} add foreign key (product_key) references {{ ref('dim_product') }} (product_key)",
]) }}
-- One row per invoice line: items, quantities, prices, amounts.
-- net_huf is exact (net × the invoice's rate, not rounded): the lines of one invoice add up to its
-- revenue_huf after one rounding, as ACTUAL computes it. Never round lines before summing them.
-- line_type: goods, shipping, service, credit, correction, or advance_deduction (leave that one out
-- of revenue, as fact_invoice does). product_key: the item's version on the fulfilment date
-- (as-was, dim_product); item_code is the code as invoiced, product_code the item's code today
-- (another one after a rename): it joins dim_product.product_code where is_current (as-is).
-- Dates, customer and storno flags are copied from the invoice so lines filter on their own.
-- delivery_note_number: the delivery note the line was invoiced from (one per line on a VGy).
-- No cost here: costs and margins are in mart_margin, which only bi_margin_reader reads.

select
    l.invoice_number,
    l.line_no,
    l.delivery_note_number,
    i.issue_date,
    i.fulfilment_date,
    c.customer_key,
    i.partner_code,
    l.item_code,
    l.product_code,
    l.item_name,
    l.product_key,
    l.line_type,
    l.quantity,
    l.unit,
    l.unit_price,
    l.list_unit_price,
    l.discount_pct,
    l.vat_rate,
    l.net,
    l.vat,
    l.gross,
    i.currency,
    i.rate,
    l.net * i.rate                                              as net_huf,
    l.tariff_number,
    i.is_storno,
    i.is_cancelled
from {{ ref('invoice_line') }} l
join {{ ref('invoice') }} i on i.invoice_number = l.invoice_number
left join {{ ref('dim_customer') }} c
       on c.partner_code = i.partner_code
      and c.valid_from <= i.fulfilment_date::timestamp at time zone 'Europe/Budapest'
      and i.fulfilment_date::timestamp at time zone 'Europe/Budapest' < c.valid_to
