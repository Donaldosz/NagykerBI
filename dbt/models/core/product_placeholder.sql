-- Items that invoice lines, stock files or open supplier order files name but no loaded item
-- file contains (an inferred member): mostly old items deleted from ACTUAL, which the item export
-- no longer has; not a code renamed since (core.product_rename), which is today's item. The line
-- or the stock still needs an item. One row per such item code, with the
-- name of its newest invoice line (none for an item only the stock files know: line_count 0);
-- product_type from the special_item seed, else goods. Every build starts from raw, so a
-- placeholder disappears by itself once the item arrives in an item file.
-- Read from staging, not core.invoice_line: invoice_line takes its product from here. The dates
-- are the invoice's (invoice_header).

with unknown as (
    select l.*, h.fulfilment_date
    from {{ ref('stg_invoice_line') }} l
    left join {{ ref('invoice_header') }} h on h.invoice_number = l.invoice_number
    where l.item_code is not null
      and not exists (select 1 from {{ ref('stg_product_observation') }} o where o.product_code = l.item_code)
      and not exists (select 1 from {{ ref('product_rename') }} r where r.old_code = l.item_code)
),

stats as (
    select
        item_code,
        min(fulfilment_date)                                    as first_invoice_date,
        max(fulfilment_date)                                    as last_invoice_date,
        count(distinct (invoice_number, line_no))               as line_count
    from unknown
    group by item_code
),

names as (
    select distinct on (item_code) item_code, item_name
    from unknown
    order by item_code, range_to desc, exported_at desc, file_id desc
),

stock_only as (
    select c.product_code
    from (select product_code from {{ ref('stg_stock') }}
          union
          select product_code from {{ ref('stg_free_supplier_order') }}) c
    where not exists (select 1 from {{ ref('stg_product_observation') }} o where o.product_code = c.product_code)
      and not exists (select 1 from stats s where s.item_code = c.product_code)
      and not exists (select 1 from {{ ref('product_rename') }} r where r.old_code = c.product_code)
)

select
    md5('placeholder|' || s.item_code)                          as product_key,
    s.item_code                                                 as product_code,
    n.item_name                                                 as product_name,
    coalesce(si.line_type, 'goods')                             as product_type,
    s.first_invoice_date,
    s.last_invoice_date,
    s.line_count
from stats s
join names n on n.item_code = s.item_code
left join {{ ref('special_item') }} si on si.item_code = s.item_code

union all

select
    md5('placeholder|' || o.product_code)                       as product_key,
    o.product_code,
    null                                                        as product_name,
    coalesce(si.line_type, 'goods')                             as product_type,
    null                                                        as first_invoice_date,
    null                                                        as last_invoice_date,
    0                                                           as line_count
from stock_only o
left join {{ ref('special_item') }} si on si.item_code = o.product_code
