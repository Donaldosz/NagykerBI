-- 019_dbt_result_explained.sql
-- Explained warnings: for every test that warns, fails or errors, tools/dbt_run.py stores what a
-- hit means, what to do, and the first rows the test returned. python -m tools.dbt_warnings prints
-- them again for any run. Passing tests, models and seeds leave the three columns empty.
-- The example rows are pipeline data (partner codes, item numbers, sometimes names); meta is not
-- readable by bi_reader, like core.

alter table meta.dbt_result
    add column explanation text,        -- what a hit means (the test's meta.explain, or a generic text)
    add column action      text,        -- what to do (meta.fix)
    add column sample      json;        -- up to 5 rows the test returned, as a JSON array of objects
                                        -- (json, not jsonb: keeps the columns in the test's order)
