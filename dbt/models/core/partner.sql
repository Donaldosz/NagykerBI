-- Partners with history (SCD Type 2): one row per version.
--
-- A new version starts when anything that DESCRIBES the partner changes: name, email, group,
-- price column, currency, address fields, country, county, payment method, credit limit,
-- tax number, note. Not versioned:
--   own_contact_name     latest value on every version (decision: no history needed)
--   open_invoice_amount  a measure, not a description; latest exported value and its time
-- The first version is assumed to have held since var('valid_from_min'), so older invoices find
-- a version; observed_from says when it was really first seen.
-- As-was: join facts on partner_code and valid_from <= date < valid_to.
-- As-is:  join on partner_code where is_current.

{% set tracked = [
    'name', 'email', 'group_id', 'price_id', 'currency', 'zipcode', 'city', 'district', 'street',
    'country', 'county', 'payment_method_id', 'credit_limit', 'vat_number', 'description'
] %}

with observations as (
    select o.*, place.country, place.county
    from {{ ref('partner_observation') }} o
    -- country and county exist only on the addresses: the default székhely (type 1),
    -- falling back to the default billing address (type 3)
    left join lateral (
        select a.country, a.county
        from {{ ref('stg_partner_address') }} a
        where a.row_id = o.row_id and a.address_type in (1, 3)
        order by a.address_type, a.is_default desc nulls last, a.address_no
        limit 1
    ) place on true
),

versions as (
    {{ scd2('observations', ['partner_code'], ['exported_at', 'file_id'], tracked) }}
),

latest as (
    select
        partner_code,
        own_contact_name,
        open_invoice_amount,
        exported_at                                             as last_seen_at
    from observations
    where is_latest
),

first_seen as (
    select partner_code, min(exported_at) as first_seen_at
    from observations
    group by partner_code
),

latest_full_file as (
    select file_id
    from {{ ref('stg_partner') }}
    where file_kind = 'full'
    order by exported_at desc, file_id desc
    limit 1
),

in_latest_full as (
    select distinct partner_code
    from {{ ref('stg_partner') }}
    where file_id = (select file_id from latest_full_file)
)

select
    {{ version_key('v.partner_code', 'v.observed_from') }}     as partner_key,
    v.partner_code,
    v.version_no,
    v.valid_from,
    v.valid_to,
    v.is_current,
    v.observed_from,
    v.file_kind                                                 as source_file_kind,
    v.file_id                                                   as source_file_id,
    v.partner_internal_id,
    v.name,
    v.email,
    v.group_id,
    v.price_id,
    v.currency,
    v.zipcode,
    v.city,
    v.district,
    v.street,
    v.country,
    v.county,
    v.payment_method_id,
    v.credit_limit,
    v.vat_number,
    v.description,
    l.own_contact_name,
    l.open_invoice_amount,
    l.last_seen_at                                              as open_invoice_amount_at,
    f.first_seen_at,
    l.last_seen_at,
    lf.partner_code is not null                                 as in_latest_full_export
from versions v
join latest l on l.partner_code = v.partner_code
join first_seen f on f.partner_code = v.partner_code
left join in_latest_full lf on lf.partner_code = v.partner_code
