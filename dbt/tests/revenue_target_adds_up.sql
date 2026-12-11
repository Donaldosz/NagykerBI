-- The daily targets of every year with a target add up to the year's target (mart.fact_revenue_pacing
-- splits it into months, then weekdays). Exact up to rounding in the divisions: 1 HUF is allowed.

select year, max(year_target_huf) as year_target_huf, sum(target_huf) as daily_targets_huf
from {{ ref('fact_revenue_pacing') }}
where year_target_huf is not null
group by year
having abs(sum(target_huf) - max(year_target_huf)) > 1
