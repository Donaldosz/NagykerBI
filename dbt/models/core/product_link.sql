-- Links between items, current state: the links in each item's current content, with the link
-- type's name (dbt/seeds/product_link_type.csv). The linked item need not be in the item export.

select
    l.product_code,
    l.link_no,
    l.linked_product_code,
    l.link_type,
    t.link_type_name,
    t.link_type_name_en,
    l.note,
    exists (select 1 from {{ ref('product_change') }} k where k.product_code = l.linked_product_code)
                                                                as linked_is_known
from {{ ref('stg_product_link') }} l
join {{ ref('product_change') }} ch
  on ch.product_code = l.product_code and ch.payload_hash = l.payload_hash and ch.is_latest
left join {{ ref('product_link_type') }} t on t.link_type = l.link_type
