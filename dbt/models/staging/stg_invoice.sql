-- One row per invoice per loaded file (1:1 with raw.vegszamlak), typed and renamed.
-- Only source conventions are decoded here: Hungarian dates, Igen/Nem, the one-line shipping
-- address split into its parts. Which file counts for an invoice is decided in core.

with raw_rows as (
    select r.row_id, r.file_id, r.exported_at, f.range_from, f.range_to, r.record_key, r.payload
    from {{ source('raw', 'vegszamlak') }} r
    join {{ source('meta', 'source_file') }} f on f.file_id = r.file_id
),

fields as (
    select
        row_id,
        file_id,
        exported_at,
        range_from,
        range_to,
        record_key                                              as invoice_number,
        {{ json_text('payload', 'Bizonylat típus') }}           as invoice_type_name,
        {{ json_text('payload', 'Bizonylatszám 2.') }}          as order_number,
        {{ json_text('payload', 'Kiállítás') }}                 as issue_date_text,
        {{ json_text('payload', 'Teljesítés') }}                as fulfilment_date_text,
        {{ json_text('payload', 'Esedékes') }}                  as due_date_text,
        {{ json_text('payload', 'Hová') }}                      as partner_name,
        {{ json_text('payload', 'Partnerkód') }}                as partner_code,
        {{ json_text('payload', 'Fizetési mód') }}              as payment_method_name,
        {{ json_numeric('payload', 'Nettó') }}                  as net,
        {{ json_numeric('payload', 'Bruttó') }}                 as gross,
        upper({{ json_text('payload', 'Deviza') }})             as currency,
        {{ json_text('payload', 'Előleg számla') }}             as advance_invoice_number,
        {{ json_text('payload', 'Megjegyzés') }}                as note,
        {{ json_text('payload', 'Belső megjegyzés') }}          as internal_note,
        {{ json_numeric('payload', 'Árfolyam') }}               as rate,
        {{ json_numeric('payload', 'Nettó HUF') }}              as net_huf,
        {{ json_numeric('payload', 'Áfa HUF') }}                as vat_huf,
        {{ json_numeric('payload', 'Bruttó HUF') }}             as gross_huf,
        {{ json_text('payload', 'Ügynök') }}                    as agent,
        {{ json_text('payload', 'Fizetve') }}                   as paid_text,
        {{ json_text('payload', 'Cím (hová)') }}                as ship_to,
        {{ json_text('payload', 'Létrehozva') }}                as created_at_text,
        {{ json_text('payload', 'Létrehozta') }}                as created_by,
        {{ json_numeric('payload', 'Össz. súly') }}             as total_weight,
        {{ json_text('payload', 'Szállítási mód') }}            as shipping_method,
        {{ json_text('payload', 'Sztornó státusz') }}           as storno_status,
        {{ json_text('payload', 'Sztornó számla') }}            as storno_invoice_number,
        {{ json_int('payload', 'Típus (sztornó<0)') }}          as storno_sign
    from raw_rows
)

select
    row_id,
    file_id,
    exported_at,
    range_from,
    range_to,
    invoice_number,
    split_part(invoice_number, '-', 1)                          as invoice_prefix,
    {{ document_number_part('invoice_number', 'year') }}         as invoice_year,
    {{ document_number_part('invoice_number', 'seq') }}          as invoice_seq,
    invoice_type_name,
    order_number,
    {{ hu_date('issue_date_text') }}                            as issue_date,
    {{ hu_date('fulfilment_date_text') }}                       as fulfilment_date,
    {{ hu_date('due_date_text') }}                              as due_date,
    partner_name,
    partner_code,
    payment_method_name,
    net,
    gross,
    currency,
    advance_invoice_number,
    note,
    internal_note,
    rate,
    net_huf,
    vat_huf,
    gross_huf,
    agent,
    {{ hu_bool('paid_text') }}                                  as paid_at_export,
    ship_to,
    {{ address_part('ship_to', 'name') }}                       as ship_name,
    {{ address_part('ship_to', 'country') }}                    as ship_country,
    {{ address_part('ship_to', 'postcode') }}                   as ship_postcode,
    {{ address_part('ship_to', 'city') }}                       as ship_city,
    {{ address_part('ship_to', 'street') }}                     as ship_street,
    {{ hu_timestamp('created_at_text') }}                       as created_at,
    created_by,
    total_weight,
    shipping_method,
    storno_status,
    storno_invoice_number,
    storno_sign
from fields
