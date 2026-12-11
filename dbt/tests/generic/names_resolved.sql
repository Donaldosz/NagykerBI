{#- Warns about names that join_code matched only by their beginning, or not at all.
    column_name: the matched_by column of a join_code; name_column: the name column, for the report.
    The rows are kept in schema audit (one table per test), so you can see which names they were.
    Fix: add the name to dbt/seeds/name_alias.csv (or the code to its list), then build again. A
    name ACTUAL no longer has gets an empty code there (retired): it matches nothing and no longer
    warns. -#}
{% test names_resolved(model, column_name, name_column) %}
{{ config(severity='warn', store_failures=true, schema='audit') }}
select {{ name_column }} as name, {{ column_name }} as matched_by, count(*) as occurrences
from {{ model }}
where {{ column_name }} in ('prefix', 'none')
group by 1, 2
{% endtest %}
