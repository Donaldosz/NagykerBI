-- Invoice lines: for each invoice, every line of the newest line file that has the invoice.
-- The invoice is the unit of change: files may overlap, and a newer file replaces all lines of
-- each invoice it contains (newest = the latest period end, then the latest export).
-- item_code is the code as invoiced; product_code the item's code today: another one when the code
-- was renamed since (core.product_rename), so an item's sales are grouped by product_code.
-- product_key: the version valid on the fulfilment date of the code as invoiced (core.product), else
-- of today's code (an old code no item file has: renamed before the first one), else the
-- placeholder (core.product_placeholder) when no item file has the item; NULL without an item code.
-- line_type: that item's product_type: advance_deduction (Előleg), shipping, service, credit or
-- correction (special items, item groups), goods for every other line.
-- The line export has no dates: the fulfilment date comes from the invoice's header.
-- unit_cost_last_purchase, unit_cost_weighted_avg: the item's costs when the invoice was issued, as
-- exported (HUF per unit); core.invoice_line_cost decides which cost a line's margin uses.

with newest_file as (
    select distinct on (invoice_number) invoice_number, file_id
    from {{ ref('stg_invoice_line') }}
    order by invoice_number, range_to desc, exported_at desc, file_id desc
)

select
    l.invoice_number,
    l.line_no,
    l.file_id                                                   as source_file_id,
    l.delivery_note_number,
    l.item_code,
    coalesce(r.product_code, l.item_code)                       as product_code,
    l.item_name,
    coalesce(p.product_key, t.product_key, x.product_key)       as product_key,
    coalesce(p.product_type, t.product_type, x.product_type, 'goods') as line_type,
    l.quantity,
    l.unit,
    l.list_unit_price,
    l.unit_price,
    l.discount_pct,
    l.vat_rate,
    l.net,
    l.vat,
    l.gross,
    l.line_note,
    l.tariff_number,
    l.unit_cost_last_purchase,
    l.unit_cost_weighted_avg
from {{ ref('stg_invoice_line') }} l
join newest_file n on n.invoice_number = l.invoice_number and n.file_id = l.file_id
left join {{ ref('invoice_header') }} h on h.invoice_number = l.invoice_number
left join {{ ref('product') }} p
       on p.product_code = l.item_code
      and p.valid_from <= h.fulfilment_date::timestamp at time zone 'Europe/Budapest'
      and h.fulfilment_date::timestamp at time zone 'Europe/Budapest' < p.valid_to
left join {{ ref('product_rename') }} r on r.old_code = l.item_code
left join {{ ref('product') }} t
       on p.product_key is null
      and t.product_code = r.product_code
      and t.valid_from <= h.fulfilment_date::timestamp at time zone 'Europe/Budapest'
      and h.fulfilment_date::timestamp at time zone 'Europe/Budapest' < t.valid_to
left join {{ ref('product_placeholder') }} x on x.product_code = l.item_code
