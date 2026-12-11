-- 012_dbt_result.sql
-- One row per model, seed and test in every dbt build / run / seed / test, written by
-- tools/dbt_run.py (the run itself is a meta.pipeline_run row with component 'dbt').
-- The dbt test pass rate and model build times for the evaluation are read from here.

create table meta.dbt_result (
    run_id          bigint        not null references meta.pipeline_run (run_id),
    unique_id       text          not null,       -- e.g. model.bi_platform.partner
    resource_type   text          not null,       -- model | seed | test | snapshot
    status          text          not null,       -- models: success | error | skipped;
                                                  -- tests: pass | warn | fail | error | skipped
    failures        integer,                      -- tests: rows the test returned
    execution_time  numeric(10, 3),               -- seconds
    message         text,
    primary key (run_id, unique_id)
);
