{{ config(post_hook=[
    "alter table {{ this }} add primary key (product_code)",
    "alter table {{ this }} add foreign key (product_key) references {{ ref('dim_product') }} (product_key)",
]) }}
-- Stock now: one row per item, every current item of dim_product (placeholders too), with its
-- stock from the newest stock data and its open supplier orders not reserved for a customer order.
-- For the employees' quick look per item, dead stock (in stock, no sale for long) and the list of
-- items without stock data (is_stock_tracked false). No values here: stock values are costs and
-- live in mart_margin.fact_stock_month_end.
--   stock_qty         NULL when the item is not tracked (in no stock file, or missing from the
--                     newest full one)
--   stock_since       the day the quantity was first seen as it is now
--   stock_known_at    the export time of the newest stock file
--   free_order_qty    open supplier orders no customer order has reserved (szabad_szr_export);
--                     only the orders entered in ACTUAL, so a lower bound; 0 if none
--   last_sale_date    the newest fulfilment day of a goods line, storno pairs left out (under an
--                     old code too: sales count for the item's code today)

with stock as (
    select * from {{ ref('stock_level') }} where is_current
),

free_order as (
    select * from {{ ref('free_supplier_order') }} where is_current
),

newest_file as (
    select max(exported_at) as stock_known_at from {{ ref('stg_stock') }}
),

sales as (
    select product_code, max(fulfilment_date) as last_sale_date
    from ({{ sold_lines() }}) l
    group by product_code
)

select
    p.product_key,
    p.product_code,
    coalesce(s.is_tracked, false)                               as is_stock_tracked,
    case when s.is_tracked then s.quantity end                  as stock_qty,
    case when s.is_tracked then (s.valid_from at time zone 'Europe/Budapest')::date end as stock_since,
    n.stock_known_at,
    coalesce(f.quantity, 0)                                     as free_order_qty,
    (f.valid_from at time zone 'Europe/Budapest')::date         as free_order_since,
    x.last_sale_date
from {{ ref('dim_product') }} p
cross join newest_file n
left join stock s on s.product_code = p.product_code
left join free_order f on f.product_code = p.product_code
left join sales x on x.product_code = p.product_code
where p.is_current
