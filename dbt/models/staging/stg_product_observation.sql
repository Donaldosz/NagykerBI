-- One row per item per loaded cikk_export file (1:1 with raw.cikk_export_observation): which
-- content (payload_hash) the item had in that file. The content itself is stored once, in
-- raw.cikk_export (stg_product). Which observations are new versions is decided in core.

select
    o.observation_id,
    o.file_id,
    f.file_kind,
    o.exported_at,
    o.record_key                                                as product_code,
    o.payload_hash
from {{ source('raw', 'cikk_export_observation') }} o
join {{ source('meta', 'source_file') }} f on f.file_id = o.file_id
