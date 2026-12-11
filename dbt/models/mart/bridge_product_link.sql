{{ config(post_hook=[
    "alter table {{ this }} add primary key (product_code, link_no)",
    "alter table {{ this }} add foreign key (product_key) references {{ ref('dim_product') }} (product_key)",
    "alter table {{ this }} add foreign key (linked_product_key) references {{ ref('dim_product') }} (product_key)",
]) }}
-- Links between items (a bridge: an item links to several items and is linked from several),
-- current state. Substitute items (link type 1) form the substitute groups of dim_product;
-- related products (6) are suggestions. Keys point to the current versions; linked_product_key
-- is NULL when the linked item is in no item file.

select
    l.product_code,
    l.link_no,
    p.product_key,
    l.linked_product_code,
    lp.product_key                                              as linked_product_key,
    l.link_type,
    l.link_type_name,
    l.link_type_name_en
from {{ ref('product_link') }} l
join {{ ref('product') }} p on p.product_code = l.product_code and p.is_current
left join {{ ref('product') }} lp on lp.product_code = l.linked_product_code and lp.is_current
