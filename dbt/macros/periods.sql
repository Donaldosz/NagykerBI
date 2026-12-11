{#- Periods measured to a day: the windows of "the last N months" that the marts and the lookup
    count, so every one of them starts on the same day for the same end. -#}

{#- The first day of the window of `months` months that ends on `day` (both SQL expressions; day a
    date): the window is [window_start(day, months), day]. A day d is in it when d + `months`
    months falls after `day`. At a month end that is exactly the `months` calendar months up to
    it; on another day the window starts the day after the same day `months` months earlier, or
    on the 1st of the next month where that day does not exist (the 29th to 31st). PostgreSQL moves
    a missing day to the month's last day, so each of the two terms alone is a day off in some
    cases (2029-02-28: the first gives 2028-02-29; 2028-02-28: the second gives 2027-02-28); the
    later of the two is always right. The window of the same length before it:
    [window_start(window_start(day, months) - 1, months), window_start(day, months) - 1]. -#}
{% macro window_start(day, months) -%}
    greatest((({{ day }}) - make_interval(months => {{ months }}) + interval '1 day')::date,
             (({{ day }}) + 1 - make_interval(months => {{ months }}))::date)
{%- endmacro %}
