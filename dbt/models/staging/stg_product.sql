-- One row per distinct content of an item (1:1 with raw.cikk_export, which stores each content
-- once; stg_product_observation says which file had which content), typed and renamed.
-- Only source conventions are decoded here: empty = NULL; 0 = not set for the stock levels, the
-- maximum order quantity and the weighted average price (an item never bought).
-- Prices, links and suppliers are lists of their own (stg_product_price, _link, _supplier).
-- name_de and name_4 (ACTUAL's third and fourth item name) are not read: empty in every export of
-- ours; raw keeps them, so reading them later is a rebuild, not a reload.

select
    c.row_id,
    c.record_key                                                as product_code,
    c.payload_hash,
    {{ json_int('c.payload', 'primary_id') }}                   as product_internal_id,
    {{ json_text('c.payload', 'category_id') }}                 as group_code,
    {{ json_text('c.payload', 'name_hu') }}                     as product_name,
    {{ json_text('c.payload', 'name_en') }}                     as product_name_en,
    {{ json_text('c.payload', 'description_hu') }}              as description,
    {{ json_text('c.payload', 'supplier') }}                    as supplier_name,
    {{ json_text('c.payload', 'supplier_product_id') }}         as supplier_part_no,
    {{ json_text('c.payload', 'ctn') }}                         as tariff_number,
    {{ json_text('c.payload', 'kn_code') }}                     as kn_code,
    {{ json_numeric('c.payload', 'vatrate') }}                  as vat_rate,
    {{ json_int('c.payload', 'deliverytime') }}                 as delivery_days,
    {{ json_text('c.payload', 'unit') }}                        as unit,
    {{ json_bool('c.payload', 'new') }}                         as is_new,
    {{ json_bool('c.payload', 'available') }}                   as is_available,
    {{ json_numeric('c.payload', 'weight') }}                   as weight_kg,
    {{ json_text('c.payload', 'barcode') }}                     as barcode,
    {{ json_numeric('c.payload', 'minorderquantity') }}         as min_order_qty,
    nullif({{ json_numeric('c.payload', 'maxorderquantity') }}, 0) as max_order_qty,      -- 0 = no maximum
    {{ json_bool('c.payload', 'end_product') }}                 as is_discontinued,
    {{ json_text('c.payload', 'storage_location') }}            as storage_location,
    {{ json_bool('c.payload', 'active') }}                      as is_active,
    {{ json_text('c.payload', 'unit1') }}                       as extra_unit,
    {{ json_numeric('c.payload', 'unit1_conversion_nr') }}      as extra_unit_conversion,
    {{ json_numeric('c.payload', 'min_sell_quantity') }}        as min_sale_qty,
    nullif({{ json_numeric('c.payload', 'minstock') }}, 0)      as min_stock,             -- 0 = not set
    nullif({{ json_numeric('c.payload', 'optstock') }}, 0)      as opt_stock,
    nullif({{ json_numeric('c.payload', 'maxstock') }}, 0)      as max_stock,
    {{ json_bool('c.payload', 'cuttable') }}                    as is_cuttable,
    nullif({{ json_numeric('c.payload', 'weighted_average_price') }}, 0) as weighted_average_cost  -- 0 = never bought
from {{ source('raw', 'cikk_export') }} c
