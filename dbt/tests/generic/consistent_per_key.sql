{#- Each value of `key` has at most one distinct value of the tested column
    (e.g. a partner code always has the same internal id). Returns the keys that have more. -#}
{% test consistent_per_key(model, column_name, key) %}
select {{ key }}, count(distinct {{ column_name }}) as distinct_values
from {{ model }}
where {{ key }} is not null
group by {{ key }}
having count(distinct {{ column_name }}) > 1
{% endtest %}
