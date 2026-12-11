{{ config(alias='item', post_hook="alter table {{ this }} add primary key (item_code)") }}
-- Every current item (placeholders too) with its list prices and its stock, for the item search
-- and for a customer's top items. A code renamed since is not an item here: it is in former_codes
-- of the item's code today (core.product_rename), and the search finds the item by it.
--   code_key, name_key    search keys (the API searches with lookup.code_key() and lookup.name_key())
--   former_codes, former_code_keys   the item's old codes, as invoiced, and their search keys
--   list_price_huf        the current net price of price column 1 (Listaár); export_price_eur of
--                         column 8 (EUR exportár). Selling prices are public, costs are not here
--   stock                 from mart.fact_stock_current: the quantity at the newest stock file, NULL
--                         when the item is not tracked; stock_since: since when it is so. It is the
--                         previous day's closing stock, not live (the BI never queries the ERP).

select
    p.product_code                                              as item_code,
    {{ code_key('p.product_code') }}                            as code_key,
    coalesce(f.former_codes, '{}')                              as former_codes,
    coalesce(f.former_code_keys, '{}')                          as former_code_keys,
    p.product_name                                              as item_name,
    {{ normalise_name('p.product_name') }}                      as name_key,
    p.unit,
    p.main_group_name,
    p.is_placeholder,
    p.is_active,
    p.is_discontinued,
    huf.net_price                                               as list_price_huf,
    eur.net_price                                               as export_price_eur,
    p.delivery_days,
    p.substitute_group,
    s.is_stock_tracked,
    s.stock_qty,
    s.stock_since,
    s.stock_known_at,
    s.free_order_qty,
    s.free_order_since
from {{ ref('dim_product') }} p
join {{ ref('fact_stock_current') }} s on s.product_code = p.product_code
left join {{ ref('product_price') }} huf
       on huf.product_code = p.product_code and huf.price_id = 1 and huf.is_current
left join {{ ref('product_price') }} eur
       on eur.product_code = p.product_code and eur.price_id = 8 and eur.is_current
left join (
    select product_code,
           array_agg(old_code order by old_code)                as former_codes,
           array_agg({{ code_key('old_code') }} order by old_code) as former_code_keys
    from {{ ref('product_rename') }}
    group by product_code
) f on f.product_code = p.product_code
where p.is_current
  and p.current_product_code = p.product_code
