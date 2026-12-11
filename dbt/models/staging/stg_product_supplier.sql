-- One row per supplier of an item per distinct content (the supplierdatas list, exploded): every
-- supplier with its part number, the default one included.

select
    c.record_key                                                as product_code,
    c.payload_hash,
    s.supplier_no,
    {{ json_text('s.item', 'supplier_name') }}                  as supplier_name,
    {{ json_text('s.item', 'supplier_product_id') }}            as supplier_part_no
from {{ source('raw', 'cikk_export') }} c
cross join lateral jsonb_array_elements({{ json_list('c.payload', 'supplierdatas') }})
    with ordinality as s(item, supplier_no)
