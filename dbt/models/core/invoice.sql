-- Invoices: one row per invoice, from the newest header file that has it (latest period end,
-- then latest export). An invoice is never edited in ACTUAL; a newer file can only differ in
-- Fizetve and the storno columns.
--
-- Derived here:
--   payment method   name → ACTUAL's id (join_code), with its payment_type from the seed
--   payment_term_days  due − fulfilment (ACTUAL computes the due date from fulfilment)
--   payment_timing   in_advance  an advance deducted (any method), a transfer in advance (Előre
--                                utalás, both names), a transfer due on or before its fulfilment or
--                                issue day, or an online card payment
--                    on_credit   a transfer (Átutalás) due after both (VGy included)
--                    A prepaid invoice whose fulfilment was moved back to the day the money came
--                    keeps its issue day as due date (2026-11-16: 27 such invoices in a sample, 18
--                    of them Átutalás), so a due date after the fulfilment alone is not credit.
--                    cash_on_delivery, immediate (cash, card terminal); NULL: unknown method
--   revenue          every line except the advance deduction (an advance-settled invoice has a 0
--                    total): summed exactly, rounded once as ACTUAL rounds an invoice total
--                    (half away from zero; to the currency's decimals, HUF to whole forints)
--   cancellation     from the storno invoices: an original keeps "Normál számla" in the file of
--                    its own issue date, the storno invoice names it in Sztornó számla

with newest as (
    select * from {{ ref('invoice_header') }}
),

lines as (
    select
        invoice_number,
        count(*)                                                as line_count,
        sum(net)                                                as lines_net,
        coalesce(sum(net) filter (where line_type <> 'advance_deduction'), 0) as items_net,
        coalesce(-sum(net) filter (where line_type = 'advance_deduction'), 0) as advance_deducted_net,
        count(*) filter (where line_type = 'advance_deduction') as advance_line_count
    from {{ ref('invoice_line') }}
    group by invoice_number
),

stornos as (
    select storno_invoice_number as original_invoice_number, invoice_number as storno_invoice_number
    from newest
    where storno_sign = -1 and storno_invoice_number is not null
),

invoices as (
    select
        i.*,
        pay.code::int                                           as payment_method_id,
        pay.matched_by                                          as payment_method_matched_by,
        pm.payment_type,
        i.due_date - i.fulfilment_date                          as payment_term_days,
        coalesce(c.decimals, 2)                                 as currency_decimals,
        l.line_count,
        l.lines_net,
        l.items_net,
        l.advance_deducted_net,
        coalesce(l.advance_line_count, 0)                       as advance_line_count,
        s.storno_invoice_number                                 as cancelled_by_invoice_number
    from newest i
    {{ join_code('i.payment_method_name', 'payment_method', 'pay') }}
    left join {{ ref('payment_method') }} pm on pm.payment_method_id = pay.code::int
    left join {{ ref('currency') }} c on c.currency = i.currency
    left join lines l on l.invoice_number = i.invoice_number
    left join stornos s on s.original_invoice_number = i.invoice_number
)

select
    invoice_number,
    file_id                                                     as source_file_id,
    invoice_prefix,
    invoice_year,
    invoice_seq,
    invoice_type_name,
    order_number,
    issue_date,
    fulfilment_date,
    due_date,
    partner_code,
    partner_name,
    payment_method_name,
    payment_method_id,
    payment_method_matched_by,
    payment_type,
    payment_term_days,
    case
        when advance_line_count > 0 then 'in_advance'
        when payment_type = 'transfer_in_advance' then 'in_advance'
        when payment_type = 'transfer' and (payment_term_days <= 0 or due_date <= issue_date) then 'in_advance'
        when payment_type = 'card' then 'in_advance'
        when payment_type = 'transfer' then 'on_credit'
        when payment_type = 'cash_on_delivery' then 'cash_on_delivery'
        when payment_type in ('cash', 'card_pos') then 'immediate'
    end                                                         as payment_timing,
    currency,
    currency_decimals,
    rate,
    net,
    gross,
    net_huf,
    vat_huf,
    gross_huf,
    line_count,
    lines_net,
    items_net,
    round(items_net, currency_decimals)                         as revenue_net,
    round(items_net * rate, 0)                                  as revenue_huf,
    round(advance_deducted_net, currency_decimals)              as advance_deducted_net,
    round(advance_deducted_net * rate, 0)                       as advance_deducted_huf,
    advance_line_count,
    advance_invoice_number,
    storno_sign = -1                                            as is_storno,
    case when storno_sign = -1 then storno_invoice_number end   as original_invoice_number,
    cancelled_by_invoice_number is not null                     as is_cancelled,
    cancelled_by_invoice_number,
    case when storno_sign = -1 then
        nullif(btrim(regexp_replace(regexp_replace(note, '<[^>]*>', ' ', 'g'), '[[:space:]]+', ' ', 'g')), '')
    end                                                         as storno_reason,
    note,
    internal_note,
    agent,
    paid_at_export,
    created_at,
    created_by,
    total_weight,
    shipping_method,
    ship_to,
    ship_name,
    ship_country,
    ship_postcode,
    ship_city,
    ship_street,
    exists (select 1 from {{ ref('partner') }} p where p.partner_code = invoices.partner_code) as partner_known
from invoices
