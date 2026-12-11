-- window_start (dbt/macros/periods.sql) on days whose answer is known, among them the leap-year and
-- month-end edges where a simpler formula is a day off. Every window in the marts and the lookup
-- starts here, so a wrong first day moves a day's invoices between two windows everywhere.

with cases (day, months, expected) as (values
    (date '2026-12-10', 12, date '2025-12-11'),   -- an ordinary day: the day after, a year earlier
    (date '2026-11-30', 12, date '2025-12-01'),   -- a month end: the 12 calendar months
    (date '2028-02-29', 12, date '2027-03-01'),   -- a leap day
    (date '2029-02-28', 12, date '2028-03-01'),   -- February's end after a leap year (not 2028-02-29)
    (date '2028-02-28', 12, date '2027-03-01'),   -- Feb 28 in a leap year, not its end (not 2027-02-28)
    (date '2026-04-30', 6, date '2025-11-01')     -- a shorter window at a 30-day month's end (not 10-31)
)

select day, months, expected, {{ window_start('day', 'months') }} as got
from cases
where {{ window_start('day', 'months') }} <> expected
