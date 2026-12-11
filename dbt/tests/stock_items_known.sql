-- Items in the newest stock file or the newest open supplier order file that no loaded item file
-- has: they stand in dim_product as placeholders (no name, group or price), and the stock value
-- misses their cost. Also the check on the files' encoding: an accented item code read in the
-- wrong encoding would match no item. Only once an item file has been loaded. Warn; the rows are
-- kept in the audit schema.

{{ config(severity='warn', store_failures=true, schema='audit') }}

with newest_files as (
    select distinct on (source_id) file_id, source_id
    from {{ source('meta', 'source_file') }}
    where source_id in ('keszlet_export', 'szabad_szr_export')
    order by source_id, exported_at desc, file_id desc
),

codes as (
    select s.product_code, 'keszlet_export' as source_id
    from {{ ref('stg_stock') }} s join newest_files f on f.file_id = s.file_id
    union
    select o.product_code, 'szabad_szr_export'
    from {{ ref('stg_free_supplier_order') }} o join newest_files f on f.file_id = o.file_id
)

select c.product_code, c.source_id
from codes c
join {{ ref('product_placeholder') }} x on x.product_code = c.product_code
where exists (select 1 from {{ source('raw', 'cikk_export_observation') }})
