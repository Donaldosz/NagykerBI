-- Partner addresses with history (SCD Type 2): one row per address version.
--
-- An address is identified by partner_code + address_ref: its ACTUAL address_id, or
-- 'type-<address_type>' where the file has no id (backfill). Every file holds the partner's
-- complete address list, so an address missing from a later observation of its partner was
-- deleted: its last version ends there, and it has no current row. If it comes back, it gets
-- a new version.
-- Only addresses present in the partner's first observation are backdated to valid_from_min;
-- an address added later is valid from when it was first seen.

{% set tracked = [
    'is_present', 'address_name', 'address_type', 'address_type_name', 'is_default', 'zipcode',
    'city', 'district', 'street', 'country', 'county', 'email', 'phone'
] %}

with observations as (
    select
        row_id, file_id, exported_at, partner_code,
        row_number() over (partition by partner_code order by exported_at, file_id) = 1 as is_first_observation
    from {{ ref('partner_observation') }}
),

addresses as (
    select
        a.*,
        coalesce(a.address_id::text, 'type-' || coalesce(a.address_type::text, 'unknown')) as address_ref
    from {{ ref('stg_partner_address') }} a
    where a.row_id in (select row_id from observations)
),

first_seen as (
    select partner_code, address_ref, min(exported_at) as first_seen_at
    from addresses
    group by partner_code, address_ref
),

-- every observation of the partner since the address was first seen: present or not
observed as (
    select
        o.partner_code,
        f.address_ref,
        o.row_id,
        o.file_id,
        o.exported_at,
        o.is_first_observation,
        a.row_id is not null                                    as is_present,
        a.address_id,
        a.address_name,
        a.address_type,
        a.address_type_name,
        a.is_default,
        a.zipcode,
        a.city,
        a.district,
        a.street,
        a.country,
        a.county,
        a.email,
        a.phone
    from observations o
    join first_seen f
      on f.partner_code = o.partner_code and o.exported_at >= f.first_seen_at
    left join addresses a
      on a.row_id = o.row_id and a.address_ref = f.address_ref
),

versions as (
    {{ scd2('observed', ['partner_code', 'address_ref'], ['exported_at', 'file_id'], tracked,
            backdate='is_first_observation') }}
)

select
    {{ version_key("v.partner_code || '|' || v.address_ref", 'v.observed_from') }} as partner_address_key,
    v.partner_code,
    v.address_ref,
    v.address_id,
    v.valid_from,
    v.valid_to,
    v.is_current,
    v.observed_from,
    v.address_name,
    v.address_type,
    v.address_type_name,
    v.is_default,
    v.zipcode,
    v.city,
    v.district,
    v.street,
    v.country,
    v.county,
    v.email,
    v.phone
from versions v
where v.is_present
