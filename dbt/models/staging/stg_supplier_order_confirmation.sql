-- One row per open confirmed line per loaded visszaigazolas file (1:1 with raw), typed. The file
-- holds only the lines still open, and none is made when nothing is open, so the newest file can
-- be out of date. Loaded to staging only: no core or mart model is built on it (rarely entered;
-- no line id, supplier or order date).

select
    r.row_id,
    r.file_id,
    r.exported_at,
    {{ json_text('r.payload', 'order_number') }}                as order_number,
    {{ json_text('r.payload', 'product_id') }}                  as product_code,
    {{ hu_number(json_text('r.payload', 'quantity')) }}         as quantity,
    {{ hu_date(json_text('r.payload', 'confirmed_date')) }}     as confirmed_date
from {{ source('raw', 'visszaigazolas') }} r
