{{ config(post_hook="alter table {{ this }} add primary key (product_key)") }}
-- Item dimension: one row per item version (SCD Type 2), with its item group spelled out.
-- Facts store product_key (the version valid on the transaction date: as-was) and the item's code
-- today, product_code (join product_code where is_current: as-is). current_product_code is that
-- code on every version: a code renamed since (core.product_rename) keeps its own rows, which
-- point to the item's code today.
-- The group tree is flattened for dashboards: main group (the top level: mostly the supplier or
-- the brand), level 2 and 3, the item's own group and the full path. Groups are current names.
-- substitute_group: the family of interchangeable items the item belongs to (substitute links),
-- from the current links, the same on every version; group sales, makers' shares, successors.
-- Placeholder rows stand in for items that invoices name but no item file has (old deleted items):
-- one row each, valid for all time, is_placeholder true.
-- Costs are not here: margin data lives in its own schema (CR10).

select
    p.product_key,
    p.product_code,
    coalesce(r.product_code, p.product_code)                    as current_product_code,
    p.version_no,
    p.valid_from,
    p.valid_to,
    p.is_current,
    false                                                       as is_placeholder,
    p.product_name,
    p.product_name_en,
    p.product_type,
    p.group_code,
    g.group_name,
    g.main_group_name,
    g.level2_name,
    g.level3_name,
    g.group_path,
    p.supplier_name,
    p.unit,
    p.extra_unit,
    p.extra_unit_conversion,
    p.weight_kg,
    p.vat_rate,
    p.tariff_number,
    p.kn_code,
    p.is_active,
    p.is_available,
    p.is_discontinued,
    p.is_cuttable,
    p.is_new,
    p.min_stock,
    p.opt_stock,
    p.max_stock,
    p.min_order_qty,
    p.max_order_qty,
    p.min_sale_qty,
    p.delivery_days,
    sg.substitute_group,
    sg.substitute_group_size,
    p.in_latest_full_export,
    p.first_seen_at,
    p.last_seen_at
from {{ ref('product') }} p
left join {{ ref('item_group') }} g on g.group_code = p.group_code
left join {{ ref('substitute_group') }} sg on sg.product_code = p.product_code
left join {{ ref('product_rename') }} r on r.old_code = p.product_code

union all

select
    x.product_key,
    x.product_code,
    x.product_code                                              as current_product_code,
    1                                                           as version_no,
    '{{ var("valid_from_min") }}'::timestamptz                  as valid_from,
    '{{ var("valid_to_max") }}'::timestamptz                    as valid_to,
    true                                                        as is_current,
    true                                                        as is_placeholder,
    x.product_name,
    null::text                                                  as product_name_en,
    x.product_type,
    null::text                                                  as group_code,
    null::text                                                  as group_name,
    null::text                                                  as main_group_name,
    null::text                                                  as level2_name,
    null::text                                                  as level3_name,
    null::text                                                  as group_path,
    null::text                                                  as supplier_name,
    null::text                                                  as unit,
    null::text                                                  as extra_unit,
    null::numeric                                               as extra_unit_conversion,
    null::numeric                                               as weight_kg,
    null::numeric                                               as vat_rate,
    null::text                                                  as tariff_number,
    null::text                                                  as kn_code,
    null::boolean                                               as is_active,
    null::boolean                                               as is_available,
    null::boolean                                               as is_discontinued,
    null::boolean                                               as is_cuttable,
    null::boolean                                               as is_new,
    null::numeric                                               as min_stock,
    null::numeric                                               as opt_stock,
    null::numeric                                               as max_stock,
    null::numeric                                               as min_order_qty,
    null::numeric                                               as max_order_qty,
    null::numeric                                               as min_sale_qty,
    null::bigint                                                as delivery_days,
    null::text                                                  as substitute_group,
    null::bigint                                                as substitute_group_size,
    false                                                       as in_latest_full_export,
    null::timestamptz                                           as first_seen_at,
    null::timestamptz                                           as last_seen_at
from {{ ref('product_placeholder') }} x
