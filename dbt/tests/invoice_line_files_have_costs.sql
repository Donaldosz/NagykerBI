-- Line files that core takes lines from, but that have no cost columns: exported in another column
-- layout than vegszamla-sorok-export. Their lines have no cost, so they count in revenue but stay
-- out of the margin. Warn: exporting that period again in the right layout fixes it by itself
-- (core takes each invoice's lines from its newest file).

{{ config(severity='warn') }}

with files_in_use as (
    select distinct source_file_id as file_id
    from {{ ref('invoice_line') }}
)

select f.file_name, f.range_from, f.range_to, count(*) as lines
from {{ source('raw', 'vegszamla_sorok') }} r
join files_in_use u on u.file_id = r.file_id
join {{ source('meta', 'source_file') }} f on f.file_id = r.file_id
where not (r.payload ?& array['Utolsó besz.ár', 'Mérlegelt átlagár'])
group by f.file_name, f.range_from, f.range_to
