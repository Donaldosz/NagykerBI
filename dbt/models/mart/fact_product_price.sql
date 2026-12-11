{{ config(post_hook=[
    "alter table {{ this }} add primary key (product_code, price_id, valid_from)",
    "alter table {{ this }} add foreign key (product_key) references {{ ref('dim_product') }} (product_key)",
]) }}
-- Item prices over time: one row per item, price column and period in which the price held
-- (valid_from inclusive, valid_to exclusive). Prices are not additive: filter on a date
-- (valid_from <= date < valid_to) or chart valid_from, never sum across periods.
-- List and sale prices only (public); the last purchase price (-100) is a cost and stays out of
-- this schema (margin data: CR10).
-- product_key: the item's version when the price started (as-was); product_code for as-is.
-- price_column_id: the price column; a sale price (is_sale_price) belongs to the column -price_id.

select
    pp.product_code,
    p.product_key,
    pp.price_id,
    abs(pp.price_id)                                            as price_column_id,
    pc.price_column_name,
    pp.price_id < 0                                             as is_sale_price,
    pp.currency,
    pp.net_price,
    pp.gross_price,
    pp.discount_enabled,
    pp.is_active,
    pp.sale_from,
    pp.sale_until,
    pp.valid_from,
    pp.valid_to,
    pp.is_current
from {{ ref('product_price') }} pp
join {{ ref('product') }} p
  on p.product_code = pp.product_code and p.valid_from <= pp.valid_from and pp.valid_from < p.valid_to
left join {{ ref('price_column') }} pc on pc.price_id = abs(pp.price_id)
where pp.price_id <> -100
