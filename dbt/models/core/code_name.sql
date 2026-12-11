-- Every known name of every code list, normalised once: what join_code matches names against.
-- A code list is one select below. A name a code was also known by (renamed in ACTUAL, written
-- differently somewhere) is one line in the name_alias seed, not a new code. A seed line with an
-- empty code is a name ACTUAL no longer has (a retired partner group): known, but no code.
-- The seed's item codes (code_list product) are not names: core.product_rename reads them.
-- Partner groups keep every name an export ever gave them, so a file that still carries an old
-- name (a backfill, an invoice) finds its group after a rename. The name shown is the latest
-- (partner_group). Two spellings of one name are one row; one name on two codes fails the test.

with names as (
    select 'payment_method' as code_list, payment_method_id::text as code, payment_method_name as name,
           'list' as name_source
    from {{ ref('payment_method') }}
    union all
    select 'price_column', price_id::text, price_column_name, 'list'
    from {{ ref('price_column') }}
    union all
    select distinct 'partner_group', group_id, group_name, 'list'
    from {{ ref('stg_partner') }}
    where group_id is not null and group_name is not null
    union all
    select code_list, code, name, 'alias'
    from {{ ref('name_alias') }}
    where code_list <> 'product'
)

select distinct on (code_list, code, name_key)
    code_list,
    code,
    name,
    name_key,
    name_source
from (select *, {{ normalise_name('name') }} as name_key from names) n
order by code_list, code, name_key, name_source desc, name     -- 'list' before 'alias'
