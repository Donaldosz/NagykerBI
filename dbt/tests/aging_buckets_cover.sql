-- The aging bands of the aging_bucket seed cover every number of days exactly once: from -10 000 to
-- 10 000 days, each day falls in one band. Returns the days in no band or in more than one. Error:
-- an open invoice would get no band, or two rows.

with days as (
    select generate_series(-10000, 10000) as day
)

select d.day, count(b.aging_bucket) as bands
from days d
left join {{ ref('aging_bucket') }} b
       on d.day >= coalesce(b.min_days, d.day) and d.day <= coalesce(b.max_days, d.day)
group by d.day
having count(b.aging_bucket) <> 1
