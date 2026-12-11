-- Every invoice's Nettó HUF is the unrounded sum of its lines × Árfolyam, rounded once to whole
-- forints (half away from zero): ACTUAL's rule, measured on 832 real invoices (2026-10-22) and on
-- the whole history 2018–2026 (2026-11-24): every HUF invoice keeps it. Not Nettó × Árfolyam: that
-- differs by up to 2 Ft on EUR invoices.
-- One exception is accepted: ACTUAL's total may be 1 Ft further from zero (seen on 18 of about
-- 4 500 EUR invoices, each just below half a forint; how ACTUAL gets there is not known). The lines
-- are complete there (invoice_net_matches_lines checks the currency side to the cent), so 1 Ft
-- cannot be a missing line. The anonymiser's check of the real totals allows the same
-- (check_slack: 1). Revenue (core.invoice) is computed from the lines.

select invoice_number, currency, net_huf, lines_net, rate, net_huf - round(lines_net * rate, 0) as difference
from {{ ref('invoice') }}
where net_huf is distinct from round(lines_net * rate, 0)
  and not coalesce(net_huf - round(lines_net * rate, 0) = sign(lines_net), false)    -- no lines: reported
