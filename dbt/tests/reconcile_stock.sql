-- Reconciliation: the newest stock file, when it is a full one, is the stock now. Its items and
-- their total quantity equal the tracked current versions in core.stock_level and the tracked rows
-- of mart.fact_stock_current. Returns a row (= fails) when they differ.

with newest as (
    select file_id, file_kind
    from {{ source('meta', 'source_file') }}
    where source_id = 'keszlet_export'
    order by exported_at desc, file_id desc
    limit 1
),

source_file as (
    select count(*) as items, coalesce(sum(s.quantity), 0) as quantity
    from {{ ref('stg_stock') }} s
    join newest n on n.file_id = s.file_id
),

core_current as (
    select count(*) as items, coalesce(sum(quantity), 0) as quantity
    from {{ ref('stock_level') }}
    where is_current and is_tracked
),

mart_current as (
    select count(*) as items, coalesce(sum(stock_qty), 0) as quantity
    from {{ ref('fact_stock_current') }}
    where is_stock_tracked
)

select f.items as file_items, c.items as core_items, m.items as mart_items,
       f.quantity as file_quantity, c.quantity as core_quantity, m.quantity as mart_quantity
from source_file f, core_current c, mart_current m
where (select file_kind from newest) = 'full'
  and not (f.items = c.items and c.items = m.items and f.quantity = c.quantity and c.quantity = m.quantity)
