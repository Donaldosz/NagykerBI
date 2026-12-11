-- Item codes that are no longer an item's code: one row per old code, with the code its item has
-- today (product_code). Invoice lines keep the code as invoiced (item_code) and get today's code
-- from here (product_code), so an item's sales stay together across a rename.
--   found_by  item_file   ACTUAL changed the item's code and kept its internal id (primary_id):
--                         every code an id had in a loaded item file, except the code of its
--                         newest observation, is an old code of that item. Nothing to maintain.
--             name_alias  a code on old invoices only, renamed before the first loaded item file,
--                         so no item file links it to anything: dbt/seeds/name_alias.csv names it
--                         (code_list product: the old code as invoiced → today's code). Taken
--                         only when today's code is in an item file; name_alias_codes_exist
--                         reports the others. A target renamed since is followed to its code today.
-- A code that is today some other item's code was reused by ACTUAL, not renamed: left out (the
-- product test consistent_per_key on product_internal_id warns about it).

with codes as (
    select product_internal_id, product_code, max(last_seen_at) as last_seen_at, max(observed_from) as observed_from
    from {{ ref('product') }}
    where product_internal_id is not null
    group by product_internal_id, product_code
),

today as (
    select distinct on (product_internal_id) product_internal_id, product_code
    from codes
    order by product_internal_id, last_seen_at desc, observed_from desc, product_code
),

from_item_files as (
    select c.product_code as old_code, t.product_code, 'item_file' as found_by
    from codes c
    join today t on t.product_internal_id = c.product_internal_id and t.product_code <> c.product_code
    where not exists (select 1 from today o where o.product_code = c.product_code)
),

from_seed as (
    select a.name as old_code, coalesce(f.product_code, a.code) as product_code, 'name_alias' as found_by
    from {{ ref('name_alias') }} a
    left join from_item_files f on f.old_code = a.code
    where a.code_list = 'product'
      and exists (select 1 from {{ ref('product') }} p where p.product_code = a.code)
)

select old_code, product_code, found_by from from_item_files
union all
select old_code, product_code, found_by from from_seed
