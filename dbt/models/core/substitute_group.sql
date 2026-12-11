-- Substitute groups: items connected through substitute links (link type 1), in either
-- direction and across several steps (A → B and B → C put A, B and C into one group). One row
-- per item in a group; items without substitute links have none.
-- The group is named after its member code that comes first in byte order (collate "C", so the
-- name does not depend on the database's collation).

with recursive edges as (
    select product_code as a, linked_product_code as b
    from {{ ref('product_link') }}
    where link_type = 1 and linked_product_code <> product_code
    union
    select linked_product_code, product_code
    from {{ ref('product_link') }}
    where link_type = 1 and linked_product_code <> product_code
),

reach (product_code, member) as (
    select distinct a, a from edges
    union
    select r.product_code, e.b
    from reach r
    join edges e on e.a = r.member
)

select
    product_code,
    min(member collate "C")                                     as substitute_group,
    count(*)                                                    as substitute_group_size
from reach
group by product_code
