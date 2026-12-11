-- Every line of dbt/seeds/name_alias.csv points at a code that exists. Returns the lines that do
-- not (a typo in the code or in the list name).
--   payment_method, price_column  lists from seeds: every line is checked
--   partner_group, product        lists from the loaded files: a line is checked once a loaded row
--                                 uses it (a partner with that group name, an invoice line with
--                                 that old item code). The seed holds real codes, which test and
--                                 anonymised data do not have; there no row uses the line
--   an empty code                 a name ACTUAL no longer has (a retired group): nothing to point at

with aliases as (
    select code_list, name, code, {{ normalise_name('name') }} as name_key
    from {{ ref('name_alias') }}
),

seed_lists as (
    select a.code_list, a.name, a.code
    from aliases a
    where a.code_list in ('payment_method', 'price_column')
      and a.code is not null
      and not exists (
          select 1 from {{ ref('code_name') }} l
          where l.code_list = a.code_list and l.code = a.code and l.name_source = 'list'
      )
),

groups as (
    select a.code_list, a.name, a.code
    from aliases a
    where a.code_list = 'partner_group'
      and a.code is not null
      and exists (
          select 1 from {{ ref('partner_observation') }} o
          where o.group_matched_by = 'exact' and {{ normalise_name('o.group_name') }} = a.name_key
      )
      and not exists (select 1 from {{ ref('partner_group') }} g where g.group_id = a.code)
),

items as (
    select a.code_list, a.name, a.code
    from aliases a
    where a.code_list = 'product'
      and exists (select 1 from {{ ref('stg_invoice_line') }} l where l.item_code = a.name)
      and (a.code is null
           or not exists (select 1 from {{ ref('product') }} p where p.product_code = a.code))
),

unknown_lists as (
    select a.code_list, a.name, a.code
    from aliases a
    where a.code_list not in ('payment_method', 'price_column', 'partner_group', 'product')
)

select * from seed_lists
union all
select * from groups
union all
select * from items
union all
select * from unknown_lists
