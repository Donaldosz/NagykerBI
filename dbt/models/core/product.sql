-- Items with history (SCD Type 2): one row per version.
--
-- A new version starts when anything that DESCRIBES the item changes: names, item group,
-- default supplier, codes, units, weight, VAT, the flags, stock levels and order quantities.
-- Prices and costs are measures with their own history (product_price; costs: CR10), not here.
-- The first version is assumed to have held since var('valid_from_min'), so older invoices find
-- a version; observed_from says when it was really first seen.
-- product_type: the special_item seed by item code, else the item group's line type
-- (item_group_line_type seed), else goods. Invoice lines take it from the version they sold.
-- As-was: join facts on product_code and valid_from <= date < valid_to.
-- As-is:  join on product_code where is_current.

{% set tracked = [
    'product_name', 'product_name_en', 'description', 'group_code',
    'supplier_name', 'supplier_part_no', 'tariff_number', 'kn_code', 'vat_rate', 'unit', 'extra_unit',
    'extra_unit_conversion', 'weight_kg', 'barcode', 'is_new', 'is_available', 'is_active', 'is_discontinued',
    'is_cuttable', 'storage_location', 'delivery_days', 'min_order_qty', 'max_order_qty', 'min_sale_qty',
    'min_stock', 'opt_stock', 'max_stock'
] %}

with observations as (
    select
        ch.file_id, ch.file_kind, ch.exported_at, ch.first_seen_at, ch.last_seen_at, ch.in_latest_full_export,
        c.*
    from {{ ref('product_change') }} ch
    join {{ ref('stg_product') }} c on c.product_code = ch.product_code and c.payload_hash = ch.payload_hash
),

versions as (
    {{ scd2('observations', ['product_code'], ['exported_at', 'file_id'], tracked) }}
)

select
    {{ version_key('v.product_code', 'v.observed_from') }}     as product_key,
    v.product_code,
    v.version_no,
    v.valid_from,
    v.valid_to,
    v.is_current,
    v.observed_from,
    v.file_kind                                                 as source_file_kind,
    v.file_id                                                   as source_file_id,
    v.product_internal_id,
    v.product_name,
    v.product_name_en,
    v.description,
    v.group_code,
    coalesce(s.line_type, t.line_type, 'goods')                 as product_type,
    v.supplier_name,
    v.supplier_part_no,
    v.tariff_number,
    v.kn_code,
    v.vat_rate,
    v.unit,
    v.extra_unit,
    v.extra_unit_conversion,
    v.weight_kg,
    v.barcode,
    v.is_new,
    v.is_available,
    v.is_active,
    v.is_discontinued,
    v.is_cuttable,
    v.storage_location,
    v.delivery_days,
    v.min_order_qty,
    v.max_order_qty,
    v.min_sale_qty,
    v.min_stock,
    v.opt_stock,
    v.max_stock,
    v.first_seen_at,
    v.last_seen_at,
    v.in_latest_full_export
from versions v
left join {{ ref('special_item') }} s on s.item_code = v.product_code
left join {{ ref('item_group_line_type') }} t on t.group_code = v.group_code
