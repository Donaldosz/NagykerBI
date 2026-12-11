-- One row per price of an item per distinct content (the prices list, exploded).
-- price_id: the price column (dbt/seeds/price_column.csv); -1 … -10 the sale price of a column,
-- with its first and last day; -100 the last purchase price (HUF).

select
    c.record_key                                                as product_code,
    c.payload_hash,
    p.price_no,
    {{ json_int('p.item', 'price_id') }}                        as price_id,
    {{ json_numeric('p.item', 'net_price') }}                   as net_price,
    {{ json_numeric('p.item', 'gross_price') }}                 as gross_price,
    upper({{ json_text('p.item', 'currency') }})                as currency,
    {{ json_bool('p.item', 'discount_enabled') }}               as discount_enabled,
    {{ json_numeric('p.item', 'base_price') }}                  as base_price,
    {{ json_bool('p.item', 'active') }}                         as is_active,
    {{ hu_date(json_text('p.item', 'date_from')) }}             as sale_from,
    {{ hu_date(json_text('p.item', 'date_until')) }}            as sale_until
from {{ source('raw', 'cikk_export') }} c
cross join lateral jsonb_array_elements({{ json_list('c.payload', 'prices') }})
    with ordinality as p(item, price_no)
