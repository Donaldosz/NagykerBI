-- One row per address per partner per loaded file (the partneraddresses list, exploded).

with raw_rows as (
    select r.row_id, r.file_id, r.exported_at, r.record_key, r.payload
    from {{ source('raw', 'partner_export') }} r
),

items as (
    select
        r.row_id,
        r.file_id,
        r.exported_at,
        r.record_key                                            as partner_code,
        a.address_no,
        {{ json_int('a.item', 'address_id') }}                  as address_id,
        {{ json_text('a.item', 'address_name') }}               as address_name,
        {{ json_int('a.item', 'address_type') }}                as address_type,
        {{ json_text('a.item', 'address_type_name') }}          as address_type_name,
        {{ json_bool('a.item', 'default_address') }}            as is_default,
        {{ json_text('a.item', 'zipcode') }}                    as zipcode,
        {{ json_text('a.item', 'city') }}                       as city_as_exported,
        {{ json_text('a.item', 'district') }}                   as district_as_exported,
        {{ json_text('a.item', 'street') }}                     as street,
        {{ json_text('a.item', 'country') }}                    as country,
        {{ json_text('a.item', 'county') }}                     as county,
        lower({{ json_text('a.item', 'email1') }})              as email,
        {{ json_text('a.item', 'tel1') }}                       as phone
    from raw_rows r
    cross join lateral jsonb_array_elements({{ json_list('r.payload', 'partneraddresses') }})
        with ordinality as a(item, address_no)
)

select
    row_id,
    file_id,
    exported_at,
    partner_code,
    address_no,
    address_id,
    address_name,
    address_type,
    address_type_name,
    is_default,
    zipcode,
    {{ city_name('city_as_exported') }}                         as city,
    coalesce({{ district_roman(district_token('district_as_exported')) }},
             {{ district_roman(district_in_city('city_as_exported')) }},
             {{ district_from_zip('zipcode', city_name('city_as_exported')) }}) as district,
    street,
    country,
    county,
    email,
    phone
from items
