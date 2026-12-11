-- One row per link of an item to another item per distinct content (the productlinks list,
-- exploded). link_type: dbt/seeds/product_link_type.csv (1 substitute, 6 related product).

select
    c.record_key                                                as product_code,
    c.payload_hash,
    l.link_no,
    {{ json_text('l.item', 'productlink_id') }}                 as linked_product_code,
    {{ json_text('l.item', 'name_hu') }}                        as linked_product_name,
    {{ json_int('l.item', 'type') }}                            as link_type,
    {{ json_text('l.item', 'extratext_hu') }}                   as note
from {{ source('raw', 'cikk_export') }} c
cross join lateral jsonb_array_elements({{ json_list('c.payload', 'productlinks') }})
    with ordinality as l(item, link_no)
