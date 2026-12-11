{{ config(alias='item_substitute', post_hook="alter table {{ this }} add primary key (item_code, substitute_code)") }}
-- An item's substitutes: the other members of its substitute group (core.substitute_group: items
-- linked as substitutes, also across several steps) that are items of ours (mart.dim_product,
-- placeholders too); a substitute in no item file and on no invoice cannot be offered. The API joins
-- lookup.item for their names, list prices and stock.

with ours as (
    select g.product_code, g.substitute_group
    from {{ ref('substitute_group') }} g
    join {{ ref('dim_product') }} p on p.product_code = g.product_code and p.is_current
)

select a.product_code as item_code, b.product_code as substitute_code
from ours a
join ours b on b.substitute_group = a.substitute_group and b.product_code <> a.product_code
