-- One row per item group per loaded cikkcsoportok file (1:1 with raw.cikkcsoportok), typed and
-- renamed. A top-level group has parent 0 in the file: NULL here.

select
    r.row_id,
    r.file_id,
    r.exported_at,
    {{ json_int('r.payload', '<CikkCsoportID>') }}              as group_id,
    nullif({{ json_int('r.payload', '<ParentCikkcsoportID>') }}, 0) as parent_group_id,
    {{ json_text('r.payload', 'Név') }}                         as group_name,
    {{ json_text('r.payload', 'Kód') }}                         as group_code,
    {{ json_text('r.payload', 'Megjegyzés') }}                  as note,
    {{ json_text('r.payload', 'Útvonal') }}                     as exported_path,
    {{ hu_bool(json_text('r.payload', 'Aktív')) }}              as is_active
from {{ source('raw', 'cikkcsoportok') }} r
