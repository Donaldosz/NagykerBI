-- One row per invoice line per loaded file (1:1 with raw.vegszamla_sorok), typed and renamed.
-- Amounts are exact (json_numeric): a line is Mennyiség × Érték, never rounded; only the invoice
-- totals in vegszamlak are rounded. The line has no dates: they are the invoice's (vegszamlak).
-- The two costs are the item's when the invoice was issued, in HUF per unit (0: none in ACTUAL);
-- NULL means the file had no cost columns (another column layout).

select
    r.row_id,
    r.file_id,
    r.exported_at,
    f.range_from,
    f.range_to,
    {{ json_text('r.payload', 'Bizonylatszám') }}               as invoice_number,
    {{ json_int('r.payload', 'S.sz.') }}                        as line_no,
    {{ json_text('r.payload', 'Bizonylatszám (forrás)') }}      as delivery_note_number,
    {{ json_text('r.payload', 'Cikkszám') }}                    as item_code,
    {{ json_text('r.payload', 'Megnevezés') }}                  as item_name,
    {{ json_numeric('r.payload', 'Egységár') }}                 as list_unit_price,
    {{ json_numeric('r.payload', 'Érték') }}                    as unit_price,
    {{ json_numeric('r.payload', 'Mennyiség') }}                as quantity,
    {{ json_text('r.payload', 'M.E.') }}                        as unit,
    {{ json_numeric('r.payload', 'ÁFA %') }}                    as vat_rate,
    {{ json_numeric('r.payload', 'Nettó összeg') }}             as net,
    {{ json_numeric('r.payload', 'ÁFA összeg') }}               as vat,
    {{ json_numeric('r.payload', 'Bruttó összeg') }}            as gross,
    {{ json_numeric('r.payload', 'Engedmény %') }}              as discount_pct,
    {{ json_text('r.payload', 'Sor megjegyzés') }}              as line_note,
    {{ json_text('r.payload', 'Jegyzékszám') }}                 as tariff_number,
    {{ json_numeric('r.payload', 'Utolsó besz.ár') }}           as unit_cost_last_purchase,
    {{ json_numeric('r.payload', 'Mérlegelt átlagár') }}        as unit_cost_weighted_avg
from {{ source('raw', 'vegszamla_sorok') }} r
join {{ source('meta', 'source_file') }} f on f.file_id = r.file_id
