-- The path ACTUAL exports for a group (Útvonal: the names of its parents) matches the path built
-- from the parent ids. A mismatch means the file is inconsistent (or, in the university phase,
-- that the anonymiser hid the names differently in the two columns). Warn.

{{ config(severity='warn') }}

select group_id, group_code, exported_path, parent_path
from {{ ref('item_group') }}
where level is not null
  and coalesce(exported_path, '') <> coalesce(parent_path, '')
