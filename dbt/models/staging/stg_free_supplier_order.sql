-- One row per item per loaded szabad_szr_export file (1:1 with raw), typed: the quantity on open
-- supplier orders that no customer order has reserved, when the file was exported. Only the
-- orders entered in ACTUAL. file_kind full: an item missing from the file has nothing open. The
-- quantity has a decimal comma when it is not whole (hu_number).

select
    r.row_id,
    r.file_id,
    f.file_kind,
    r.exported_at,
    r.record_key                                                as product_code,
    {{ hu_number(json_text('r.payload', 'quantity')) }}         as quantity
from {{ source('raw', 'szabad_szr_export') }} r
join {{ source('meta', 'source_file') }} f on f.file_id = r.file_id
