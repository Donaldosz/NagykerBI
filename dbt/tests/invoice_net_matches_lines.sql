-- Every invoice's Nettó is the sum of its lines rounded once, half away from zero, to the
-- currency's decimals: ACTUAL's rule, measured on 832 real invoices (2026-10-22). The
-- anonymiser keeps the rule. A row is a real problem, never rounding: an invoice without
-- lines (its line file not loaded), a missing or extra line, or header and line files from
-- different exports.

select invoice_number, net, lines_net, currency_decimals
from {{ ref('invoice') }}
where net is distinct from round(lines_net, currency_decimals)
