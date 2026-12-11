-- Item prices with history (SCD Type 2): one row per version of a price of an item, per price
-- column (price_id; -1 … -10 a column's sale price with its first and last day, -100 the last
-- purchase price). Every content of an item holds its complete price list, so a price missing
-- from a later content of its item has ended: its last version closes there, and it has no
-- current row (a sale price that is over). If it comes back, it gets a new version.
-- Not backdated: a price is known from the first file that has it. Loading older files (ACTUAL's
-- export logs) extends the history backwards with their own export times.

{% set tracked = [
    'is_present', 'net_price', 'gross_price', 'currency', 'discount_enabled', 'base_price', 'is_active',
    'sale_from', 'sale_until'
] %}

with changes as (
    select product_code, payload_hash, file_id, exported_at
    from {{ ref('product_change') }}
),

first_seen as (
    select p.product_code, p.price_id, min(ch.exported_at) as first_seen_at
    from {{ ref('stg_product_price') }} p
    join changes ch on ch.product_code = p.product_code and ch.payload_hash = p.payload_hash
    group by p.product_code, p.price_id
),

-- every content change of the item since the price was first seen: present or not
observed as (
    select
        ch.product_code,
        f.price_id,
        ch.file_id,
        ch.exported_at,
        p.price_no is not null                                  as is_present,
        p.net_price,
        p.gross_price,
        p.currency,
        p.discount_enabled,
        p.base_price,
        p.is_active,
        p.sale_from,
        p.sale_until
    from changes ch
    join first_seen f
      on f.product_code = ch.product_code and ch.exported_at >= f.first_seen_at
    left join {{ ref('stg_product_price') }} p
      on p.product_code = ch.product_code and p.payload_hash = ch.payload_hash and p.price_id = f.price_id
),

versions as (
    {{ scd2('observed', ['product_code', 'price_id'], ['exported_at', 'file_id'], tracked, backdate=false) }}
)

select
    {{ version_key("v.product_code || '|' || v.price_id", 'v.observed_from') }} as product_price_key,
    v.product_code,
    v.price_id,
    v.valid_from,
    v.valid_to,
    v.is_current,
    v.observed_from,
    v.net_price,
    v.gross_price,
    v.currency,
    v.discount_enabled,
    v.base_price,
    v.is_active,
    v.sale_from,
    v.sale_until
from versions v
where v.is_present
