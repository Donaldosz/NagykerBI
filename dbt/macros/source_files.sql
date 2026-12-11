{#- Questions about the loaded files themselves (meta.source_file), shared by the models. -#}

{#- The last day the loaded range files of a source cover (vegszamlak, vevoi_szamlak_teljesitesei):
    their data is complete up to this day. A scalar subquery; NULL before the first range file. -#}
{% macro source_known_until(source_id) -%}
    (select max(range_to) from {{ source('meta', 'source_file') }}
     where source_id = '{{ source_id }}' and file_kind = 'range')
{%- endmacro %}

{#- The first day the loaded range files of a source cover: their data starts on this day (the
    gaps between files are range_files_have_no_gaps's to report). A scalar subquery; NULL before
    the first range file. -#}
{% macro source_known_from(source_id) -%}
    (select min(range_from) from {{ source('meta', 'source_file') }}
     where source_id = '{{ source_id }}' and file_kind = 'range')
{%- endmacro %}

{#- The observations of a source whose files are snapshots (one row per record per file: stock,
    open orders), ready for scd2: every record of every file with is_present true, plus, for every
    full file (the complete state), one row with is_present false and the columns NULL for each key
    seen in an earlier file of the source but missing from this one: in a complete file a missing
    record has ended. A delta file says nothing about the keys it lacks, so it adds no such row.
    relation needs the key, file_id, file_kind, exported_at and the columns. -#}
{% macro snapshot_observations(relation, key, columns) %}
    with snapshot_files as (
        select distinct file_id, file_kind, exported_at from {{ relation }}
    ),
    snapshot_keys as (
        select {{ key }}, min(exported_at) as first_seen_at from {{ relation }} group by {{ key }}
    )
    select {{ key }}, file_id, file_kind, exported_at, true as is_present, {{ columns | join(', ') }}
    from {{ relation }}
    union all
    select k.{{ key }}, f.file_id, f.file_kind, f.exported_at, false as is_present
           {%- for c in columns %}, null as {{ c }}{% endfor %}
    from snapshot_files f
    join snapshot_keys k on k.first_seen_at < f.exported_at
    where f.file_kind = 'full'
      and not exists (select 1 from {{ relation }} o where o.file_id = f.file_id and o.{{ key }} = k.{{ key }})
{% endmacro %}

{#- The newest data of every source that has a file: range files count to the end of the last day
    they cover, the others from their export time. A query with source_id, newest_data and, for a
    source of range files, known_until: the last day they cover (NULL for the others). -#}
{% macro source_newest_data() -%}
    select
        source_id,
        max(coalesce((range_to + 1)::timestamp at time zone 'Europe/Budapest', exported_at)) as newest_data,
        max(range_to) filter (where file_kind = 'range')                                      as known_until
    from {{ source('meta', 'source_file') }}
    group by source_id
{%- endmacro %}

{#- The newest fulfilment day of the loaded invoices: the "now" of the measures over a window of
    recent invoices, so they follow the data, not the clock. A scalar subquery; NULL without invoices. -#}
{% macro newest_fulfilment_date() -%}
    (select max(fulfilment_date) from {{ ref('invoice') }})
{%- endmacro %}
