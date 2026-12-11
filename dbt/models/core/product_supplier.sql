-- Suppliers of every item, current state: the supplier list of each item's current content.
-- is_default: the item's default supplier (supplier and supplier_product_id in the export).

select
    s.product_code,
    s.supplier_no,
    s.supplier_name,
    s.supplier_part_no,
    s.supplier_name is not distinct from c.supplier_name
        and s.supplier_part_no is not distinct from c.supplier_part_no as is_default
from {{ ref('stg_product_supplier') }} s
join {{ ref('product_change') }} ch
  on ch.product_code = s.product_code and ch.payload_hash = s.payload_hash and ch.is_latest
join {{ ref('stg_product') }} c on c.product_code = ch.product_code and c.payload_hash = ch.payload_hash
