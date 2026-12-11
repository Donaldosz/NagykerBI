-- One row per invoice per loaded vevoi_szamlak_teljesitesei file (1:1 with raw), typed and renamed:
-- how far the invoice was paid when that file was exported. Which rows count is decided in core.
-- Only source conventions are decoded here: Hungarian dates and times, and the matched amounts,
-- which the export writes positive also on a negative (storno) invoice: here they carry the
-- invoice's sign, in the invoice's currency (Pontozott összeg (dev.) is 0 on a HUF invoice).
-- Pontozás ideje has only the day before 2023 (ACTUAL kept no time then): matched_at is midnight.

with raw_rows as (
    select r.row_id, r.file_id, r.exported_at, f.range_from, f.range_to, r.record_key, r.payload
    from {{ source('raw', 'vevoi_szamlak_teljesitesei') }} r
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
        {{ json_text('payload', 'Pontozás ideje') }}            as matched_at_text,
        {{ json_text('payload', 'Típus') }}                     as document_type_name,
        {{ json_text('payload', 'Fizetési mód') }}              as payment_method_name,
        {{ json_text('payload', 'Partnerkód') }}                as partner_code,
        {{ json_text('payload', 'Kiállítás') }}                 as issue_date_text,
        {{ json_text('payload', 'Teljesítés') }}                as fulfilment_date_text,
        {{ json_text('payload', 'Esedékes') }}                  as due_date_text,
        {{ json_text('payload', 'Fizetés dátum') }}             as paid_on_text,
        {{ json_numeric('payload', 'Összeg') }}                 as total,
        upper({{ json_text('payload', 'Devizanem') }})          as currency,
        {{ json_numeric('payload', 'Egyenleg') }}               as balance,
        {{ json_numeric('payload', 'Egyenleg HUF') }}           as balance_huf_erp,
        {{ json_numeric('payload', 'Összeg HUF') }}             as total_huf,
        {{ json_numeric('payload', 'Pontozott összeg (dev.)') }} as matched_foreign,
        {{ json_numeric('payload', 'Pontozott összeg HUF') }}   as matched_huf_positive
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
    document_type_name,
    payment_method_name,
    partner_code,
    {{ hu_date('issue_date_text') }}                            as issue_date,
    {{ hu_date('fulfilment_date_text') }}                       as fulfilment_date,
    {{ hu_date('due_date_text') }}                              as due_date,
    {{ hu_timestamp('matched_at_text', allow_date=true) }}      as matched_at,
    {{ hu_date('paid_on_text') }}                               as paid_on,
    currency,
    total,
    total_huf,
    balance,
    balance_huf_erp,
    sign(total) * case when currency = 'HUF' then matched_huf_positive else matched_foreign end as matched,
    sign(total) * matched_huf_positive                          as matched_huf
from fields
