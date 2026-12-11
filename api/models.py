"""What the API answers, field by field. Each response is built through one of these models, which
let only the fields they declare through (an allow-list): a column added to a lookup table reaches
nobody until a model names it. No staff model has a cost or margin field; costs and margins have
their own endpoints and models (CustomerMargin, LineMargin, ItemMargin), open to the margin roles
only.

Amounts are decimal strings in JSON ("1234.50"), exact; dates ISO 8601. Field names are English;
the UI shows Hungarian labels.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from api.config import PASSWORD_MAX


class Model(BaseModel):
    model_config = ConfigDict(extra="ignore")   # a row's other columns are dropped, never passed on


# ── auth ──
class LoginIn(Model):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=PASSWORD_MAX * 4)


class PasswordIn(Model):
    current_password: str = Field(min_length=1, max_length=PASSWORD_MAX * 4)
    new_password: str = Field(min_length=1, max_length=PASSWORD_MAX * 4)


class UserOut(Model):
    username: str
    display_name: str
    role: str
    sees_margin: bool
    must_change_password: bool


# ── meta ──
class Health(Model):
    status: str


class SourceFreshness(Model):
    source_id: str
    newest_data: datetime | None
    known_until: date | None          # range files (invoices, payments): the last day they cover; else None
    max_age_days: int | None
    is_stale: bool | None             # older than max_age_days at the time of the request; None without a limit


class DateWindow(Model):
    window_months: int                # the lookup's "last N months" (a customer's revenue, top items, margins, buyers)
    payment_window_days: int          # the payment score's window, in days


# ── customers ──
class CustomerHit(Model):
    partner_code: str
    customer_name: str | None
    zipcode: str | None
    city: str | None
    group_name: str | None
    last_invoice_date: date | None
    is_placeholder: bool
    in_latest_full_export: bool | None


class Contact(Model):
    contact_name: str | None
    position: str | None
    is_default: bool
    is_finance_contact: bool
    phone: str | None
    mobile: str | None
    email: str | None


class Balance(Model):
    currency: str
    open_amount: Decimal
    overdue_amount: Decimal
    open_invoice_count: int
    overdue_invoice_count: int
    max_days_overdue: int | None


class PaymentScore(Model):
    judged_invoice_count: int | None
    on_time_share: Decimal | None
    avg_days_late: Decimal | None
    payment_rating: str | None        # reliable | mixed | late | too_few


class Customer(Model):
    partner_code: str
    customer_name: str | None
    vat_number: str | None
    is_placeholder: bool
    in_latest_full_export: bool | None
    group_name: str | None
    price_column_name: str | None
    currency: str | None
    payment_method_name: str | None
    pays_later: bool | None
    payment_term_days: int | None
    credit_limit: Decimal | None
    description: str | None           # free text from ACTUAL: show as text, never as HTML
    email: str | None
    country: str | None
    zipcode: str | None
    city: str | None
    street: str | None
    last_invoice_date: date | None
    revenue_recent_huf: Decimal
    revenue_previous_huf: Decimal
    payment_score: PaymentScore
    contacts: list[Contact]
    balances: list[Balance]


class MarginMonth(Model):
    month: date                       # the first day of the month
    revenue_in_margin_huf: Decimal | None
    margin_huf: Decimal | None
    margin_share: Decimal | None      # margin ÷ the revenue in the margin (0.25 = 25 %)


class CustomerMargin(Model):
    revenue_in_margin_huf: Decimal | None
    margin_huf: Decimal | None
    margin_share: Decimal | None
    revenue_outside_margin_huf: Decimal | None
    months: list[MarginMonth]         # the months of /customers/{code}/months that have lines in the margin


class RevenueMonth(Model):
    month: date                       # the first day of the month
    revenue_huf: Decimal
    is_partial: bool                  # the newest invoice's month, not over yet


class LapsedItem(Model):
    item_code: str
    item_name: str | None
    previous_invoice_count: int       # invoices with the item in the year before the quiet period
    last_bought_date: date | None


class OpenItem(Model):
    invoice_number: str
    invoice_type_name: str | None
    issue_date: date | None
    due_date: date | None
    currency: str | None
    gross: Decimal | None
    open_amount: Decimal
    open_amount_huf: Decimal | None
    payment_status: str
    payment_method_name: str | None
    days_past_due: int
    aging_bucket: str | None
    counts_for_lateness: bool


class OpenItems(Model):
    payments_known_until: date | None
    items: list[OpenItem]


class InvoiceSummary(Model):
    invoice_number: str
    partner_code: str
    invoice_type_name: str | None
    order_number: str | None
    issue_date: date | None
    fulfilment_date: date | None
    due_date: date | None
    currency: str | None
    net: Decimal | None
    gross: Decimal | None
    payment_method_name: str | None
    payment_status: str | None
    paid_date: date | None
    open_amount: Decimal | None
    days_late: int | None
    is_storno: bool
    original_invoice_number: str | None
    is_cancelled: bool
    cancelled_by_invoice_number: str | None
    line_count: int | None
    shipping_method: str | None


class InvoicePage(Model):
    page: int
    size: int
    total: int
    items: list[InvoiceSummary]


class InvoiceLine(Model):
    line_no: int
    item_code: str | None             # as invoiced
    product_code: str | None          # the item's code today (another one after a rename): the item page's
    item_name: str | None
    line_type: str | None
    quantity: Decimal | None
    unit: str | None
    unit_price: Decimal | None
    list_unit_price: Decimal | None
    discount_pct: Decimal | None
    net: Decimal | None
    currency: str | None
    delivery_note_number: str | None


class Invoice(Model):
    invoice: InvoiceSummary
    customer_name: str | None         # None: the customer has no name (or is unknown)
    lines: list[InvoiceLine]


class LineMargin(Model):
    line_no: int
    in_margin: bool
    cost_source: str | None
    unit_cost_huf: Decimal | None
    cost_huf: Decimal | None
    margin_huf: Decimal | None
    margin_share: Decimal | None


# ── items ──
class Stock(Model):
    is_stock_tracked: bool | None
    stock_qty: Decimal | None         # None: no stock data for the item (not 0)
    stock_since: date | None
    stock_known_at: datetime | None   # the newest stock file: the previous day's closing stock, not live
    free_order_qty: Decimal | None
    free_order_since: date | None


class TopItem(Model):
    item_code: str
    item_name: str | None
    rank_by_invoices: int | None
    rank_by_revenue: int | None
    invoice_count: int
    quantity: Decimal | None
    unit: str | None
    revenue_huf: Decimal | None
    last_bought_date: date | None
    last_net_unit_price: Decimal | None
    last_currency: str | None
    stock: Stock


class ItemHit(Model):
    item_code: str
    item_name: str | None
    unit: str | None
    main_group_name: str | None
    list_price_huf: Decimal | None
    is_stock_tracked: bool | None
    stock_qty: Decimal | None


class Item(Model):
    item_code: str
    former_codes: list[str]           # the item's old codes, as invoiced (renamed in ACTUAL)
    item_name: str | None
    unit: str | None
    main_group_name: str | None
    is_placeholder: bool
    is_active: bool | None
    is_discontinued: bool | None
    list_price_huf: Decimal | None
    export_price_eur: Decimal | None  # price column 8, EUR exportár
    delivery_days: int | None
    substitute_group: str | None
    stock: Stock


class Substitute(Model):
    item_code: str
    item_name: str | None
    unit: str | None
    list_price_huf: Decimal | None
    stock: Stock


class SalesMonth(Model):
    month: date                       # the first day of the month
    quantity: Decimal
    revenue_huf: Decimal
    is_partial: bool                  # the newest invoice's month, not over yet


class ItemBuyer(Model):
    partner_code: str
    customer_name: str | None
    is_placeholder: bool | None
    rank_by_invoices: int | None
    rank_by_quantity: int | None
    invoice_count: int
    quantity: Decimal | None
    unit: str | None
    last_bought_date: date | None
    last_net_unit_price: Decimal | None   # what they last paid per unit after the discount
    last_currency: str | None


class BuyerMargin(Model):
    partner_code: str
    revenue_in_margin_huf: Decimal | None
    margin_huf: Decimal | None
    margin_share: Decimal | None


class ItemMargin(Model):
    weighted_average_cost: Decimal | None
    cost_since: date | None
    last_purchase_price: Decimal | None
    last_purchase_since: date | None
    list_margin_share: Decimal | None     # (list price − cost) ÷ list price
    revenue_in_margin_huf: Decimal | None
    margin_huf: Decimal | None
    margin_share: Decimal | None
    months: list[MarginMonth]             # the months of /item/months that have lines in the margin
    buyers: list[BuyerMargin]             # the buyers of /item/customers (both rankings)
