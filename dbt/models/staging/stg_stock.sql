-- One row per item per loaded keszlet_export file (1:1 with raw), typed: the stock on hand when
-- the file was exported (the end of the day). file_kind full: the file is the complete state, so
-- an item missing from it is no longer exported (core.stock_level). The quantity has a decimal
-- comma when it is not whole (hu_number); a value of another shape stops the build.

select
    r.row_id,
    r.file_id,
    f.file_kind,
    r.exported_at,
    r.record_key                                                as product_code,
    {{ hu_number(json_text('r.payload', 'quantity')) }}         as quantity
from {{ source('raw', 'keszlet_export') }} r
join {{ source('meta', 'source_file') }} f on f.file_id = r.file_id
