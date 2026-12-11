-- Goods sold within var('stock_sold_check_days') before the newest invoice that have no stock data
-- now: in no stock file, or missing from the newest full one. Their stock, stock value and days of
-- cover are unknown. Only once a stock file has been loaded. Warn; the rows are kept in the audit
-- schema. The other items without stock data (never sold lately, services) are not a problem:
-- mart.fact_stock_current lists them all (is_stock_tracked false).

{{ config(severity='warn', store_failures=true, schema='audit') }}

with newest as (
    select {{ newest_fulfilment_date() }} as day
)

select s.product_code, s.last_sale_date
from {{ ref('fact_stock_current') }} s
join {{ ref('dim_product') }} p on p.product_key = s.product_key
cross join newest n
where not s.is_stock_tracked
  and p.product_type = 'goods'
  and s.last_sale_date > n.day - {{ var('stock_sold_check_days') }}
  and exists (select 1 from {{ source('raw', 'keszlet_export') }})
