"""Customers: search, the customer page and its sections.

Every logged-in user may see every customer (the approved rule: any customer can call anyone). What
limits copying them all: a search needs SEARCH_MIN characters and returns SEARCH_LIMIT hits, there
is no "list all", invoices come in pages, each user has a request limit, and opening a customer
page is logged (who, when, which customer; never what was searched).
"""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from api.auth import User, log_access, pools, require_margin, require_user
from api.config import PAGE_SIZE, PAGE_SIZE_MAX, SEARCH_LIMIT, SEARCH_MAX, SEARCH_MIN
from api.db import pool_for
from api.models import (Balance, Contact, Customer, CustomerHit, CustomerMargin, InvoicePage, InvoiceSummary, LapsedItem,
                        MarginMonth, OpenItem, OpenItems, PaymentScore, RevenueMonth, Stock, TopItem)

router = APIRouter(prefix="/customers", tags=["customers"])

PartnerCode = Annotated[str, Path(pattern=r"^[0-9A-Za-z]{1,20}$", description="Partnerkód")]
RANK_COLUMN = {"invoices": "rank_by_invoices", "revenue": "rank_by_revenue"}   # whitelist: never user text in SQL


@router.get("", response_model=list[CustomerHit], summary="Search customers by name, partner code or tax number")
def search(request: Request, user: Annotated[User, Depends(require_user)],
           q: Annotated[str, Query(min_length=SEARCH_MIN, max_length=SEARCH_MAX)]) -> list[CustomerHit]:
    """Every hit, never a guess: names that differ only in accents have the same key and all come
    back, each with its code, place and group. Order: the code typed exactly; the name exactly as
    typed (accents too); the same name ignoring case and accents; names that start with it; names
    that contain it; then the most recent invoice first. Digits alone also match a partner code
    (leading zeros do not matter) or the start of a tax number."""
    text = q.strip()
    digits = text.isdigit()
    with pools(request).connection(pool_for(user.role)) as conn:
        rows = conn.execute("""
            with k as (select lookup.name_key(%(q)s) as name_key)
            select c.*
            from lookup.customer c, k
            where strpos(c.name_key, k.name_key) > 0
               or (%(digits)s and (ltrim(c.partner_code, '0') = ltrim(%(q)s, '0')
                                   or starts_with(c.vat_key, %(q)s)))
            order by (%(digits)s and ltrim(c.partner_code, '0') = ltrim(%(q)s, '0')) desc,
                     lower(c.customer_name) = lower(%(q)s) desc,
                     c.name_key = k.name_key desc,
                     starts_with(c.name_key, k.name_key) desc,
                     c.last_invoice_date desc nulls last,
                     c.partner_code
            limit %(limit)s""", {"q": text, "digits": digits, "limit": SEARCH_LIMIT}).fetchall()
    return [CustomerHit(**r) for r in rows]


@router.get("/{code}", response_model=Customer, summary="A customer's page: details, contacts, balance, payment score")
def customer(request: Request, user: Annotated[User, Depends(require_user)], code: PartnerCode) -> Customer:
    with pools(request).connection(pool_for(user.role)) as conn:
        row = conn.execute("select * from lookup.customer where partner_code = %s", (code,)).fetchone()
        if row is None:
            raise HTTPException(404, "not_found")
        contacts = conn.execute("""select * from lookup.customer_contact where partner_code = %s
                                   order by is_default desc, is_finance_contact desc, contact_name""", (code,)).fetchall()
        balances = conn.execute("select * from lookup.customer_balance where partner_code = %s order by currency",
                                (code,)).fetchall()
    log_access(request, user.user_id, "customer_open", code)
    return Customer(**row, payment_score=PaymentScore(**row), contacts=[Contact(**c) for c in contacts],
                    balances=[Balance(**b) for b in balances])


@router.get("/{code}/margin", response_model=CustomerMargin,
            summary="A customer's margin over the last year (management, finance, admin)")
def customer_margin(request: Request, user: Annotated[User, Depends(require_margin)], code: PartnerCode) -> CustomerMargin:
    with pools(request).connection(pool_for(user.role)) as conn:
        row = conn.execute("select * from lookup_margin.customer_margin where partner_code = %s", (code,)).fetchone()
        months = conn.execute("select * from lookup_margin.customer_month_margin where partner_code = %s order by month",
                              (code,)).fetchall()
    return CustomerMargin(**(row or {"revenue_in_margin_huf": None, "margin_huf": None, "margin_share": None,
                                     "revenue_outside_margin_huf": None}),
                          months=[MarginMonth(**m) for m in months])


@router.get("/{code}/months", response_model=list[RevenueMonth],
            summary="A customer's revenue per month, for this year and the year before")
def months(request: Request, user: Annotated[User, Depends(require_user)], code: PartnerCode) -> list[RevenueMonth]:
    """The months up to the newest invoice's month, twice as many as the chart shows, so each month
    compares with the same month a year earlier; empty for a customer without revenue in them."""
    with pools(request).connection(pool_for(user.role)) as conn:
        rows = conn.execute("select * from lookup.customer_month where partner_code = %s order by month",
                            (code,)).fetchall()
    return [RevenueMonth(**r) for r in rows]


@router.get("/{code}/lapsed-items", response_model=list[LapsedItem],
            summary="Items the customer bought regularly but no longer")
def lapsed_items(request: Request, user: Annotated[User, Depends(require_user)], code: PartnerCode) -> list[LapsedItem]:
    with pools(request).connection(pool_for(user.role)) as conn:
        rows = conn.execute("""select * from lookup.customer_lapsed_item where partner_code = %s
                               order by previous_invoice_count desc, last_bought_date desc""", (code,)).fetchall()
    return [LapsedItem(**r) for r in rows]


@router.get("/{code}/open-items", response_model=OpenItems, summary="Open invoices with days past due and aging band")
def open_items(request: Request, user: Annotated[User, Depends(require_user)], code: PartnerCode) -> OpenItems:
    with pools(request).connection(pool_for(user.role)) as conn:
        rows = conn.execute("""select * from lookup.customer_open_item where partner_code = %s
                               order by due_date, invoice_number""", (code,)).fetchall()
    # as of the last day the payment files cover (without open items: see /freshness)
    return OpenItems(payments_known_until=rows[0]["payments_known_until"] if rows else None,
                     items=[OpenItem(**r) for r in rows])


@router.get("/{code}/invoices", response_model=InvoicePage, summary="A customer's invoices, newest first, in pages")
def invoices(request: Request, user: Annotated[User, Depends(require_user)], code: PartnerCode,
             page: Annotated[int, Query(ge=1)] = 1,
             size: Annotated[int, Query(ge=1, le=PAGE_SIZE_MAX)] = PAGE_SIZE) -> InvoicePage:
    with pools(request).connection(pool_for(user.role)) as conn:
        total = conn.execute("select count(*) as n from lookup.customer_invoice where partner_code = %s",
                             (code,)).fetchone()["n"]
        rows = conn.execute("""select * from lookup.customer_invoice where partner_code = %s
                               order by issue_date desc, invoice_number desc limit %s offset %s""",
                            (code, size, (page - 1) * size)).fetchall()
    return InvoicePage(page=page, size=size, total=total, items=[InvoiceSummary(**r) for r in rows])


@router.get("/{code}/top-items", response_model=list[TopItem],
            summary="What the customer usually buys, by number of invoices or by revenue, with stock")
def top_items(request: Request, user: Annotated[User, Depends(require_user)], code: PartnerCode,
              by: Literal["invoices", "revenue"] = "invoices") -> list[TopItem]:
    rank = RANK_COLUMN[by]
    with pools(request).connection(pool_for(user.role)) as conn:
        rows = conn.execute(f"""select t.*, i.is_stock_tracked, i.stock_qty, i.stock_since, i.stock_known_at,
                                       i.free_order_qty, i.free_order_since
                                from lookup.customer_top_item t
                                left join lookup.item i on i.item_code = t.item_code
                                where t.partner_code = %s and t.{rank} is not null
                                order by t.{rank}""", (code,)).fetchall()
    return [TopItem(**r, stock=Stock(**r)) for r in rows]
