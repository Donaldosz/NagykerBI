"""Items: search by code or name; one item with its prices and stock, its substitutes, its sales per
month and its buyers; its costs and margins for the margin roles.

Stock is the previous day's closing stock (the newest stock file), never live: the BI does not
query the ERP. An item without stock data has no quantity (null), which is not 0. Item codes contain
slashes and spaces (VSR 1/4), so the code is a query parameter. An item's sections answer an empty
list for an unknown code; only /item itself says not_found.
"""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from api.auth import User, pools, require_margin, require_user
from api.config import SEARCH_LIMIT, SEARCH_MAX, SEARCH_MIN
from api.db import pool_for
from api.models import BuyerMargin, Item, ItemBuyer, ItemHit, ItemMargin, MarginMonth, SalesMonth, Stock, Substitute

router = APIRouter(tags=["items"])

ItemCode = Annotated[str, Query(min_length=1, max_length=60, description="Cikkszám")]
RANK_COLUMN = {"invoices": "rank_by_invoices", "quantity": "rank_by_quantity"}   # whitelist: never user text in SQL
STOCK_COLUMNS = "i.is_stock_tracked, i.stock_qty, i.stock_since, i.stock_known_at, i.free_order_qty, i.free_order_since"


@router.get("/items", response_model=list[ItemHit], summary="Search items by the start of the code or a part of the name")
def search(request: Request, user: Annotated[User, Depends(require_user)],
           q: Annotated[str, Query(min_length=SEARCH_MIN, max_length=SEARCH_MAX)]) -> list[ItemHit]:
    """The code compares only letters and digits ("pu 6,35" finds PU 6,35/4,35N); the name ignores
    case and accents. An item's old codes count as its codes (an old code finds the item it was
    renamed to). Order: the code typed exactly, codes that start with it, then names; items known
    only from invoices last."""
    with pools(request).connection(pool_for(user.role)) as conn:
        rows = conn.execute("""
            with k as (select lookup.code_key(%(q)s) as code_key, lookup.name_key(%(q)s) as name_key)
            select i.*
            from lookup.item i
            cross join k
            cross join lateral (select array_prepend(i.code_key, i.former_code_keys) as keys) c
            cross join lateral (select exists (select 1 from unnest(c.keys) x
                                               where starts_with(x, k.code_key)) as code_starts) m
            where m.code_starts or strpos(i.name_key, k.name_key) > 0
            order by k.code_key = any(c.keys) desc nulls last,
                     m.code_starts desc,
                     i.is_placeholder,
                     i.item_code
            limit %(limit)s""", {"q": q.strip(), "limit": SEARCH_LIMIT}).fetchall()
    return [ItemHit(**r) for r in rows]


@router.get("/item", response_model=Item, summary="An item: list price, EUR export price, stock, open supplier orders")
def item(request: Request, user: Annotated[User, Depends(require_user)], code: ItemCode) -> Item:
    with pools(request).connection(pool_for(user.role)) as conn:
        row = conn.execute("select * from lookup.item where item_code = %s", (code,)).fetchone()
    if row is None:
        raise HTTPException(404, "not_found")
    return Item(**row, stock=Stock(**row))


@router.get("/item/substitutes", response_model=list[Substitute],
            summary="An item's substitutes with their list prices and stock, those in stock first")
def substitutes(request: Request, user: Annotated[User, Depends(require_user)], code: ItemCode) -> list[Substitute]:
    with pools(request).connection(pool_for(user.role)) as conn:
        rows = conn.execute(f"""select i.item_code, i.item_name, i.unit, i.list_price_huf, {STOCK_COLUMNS}
                                from lookup.item_substitute s
                                join lookup.item i on i.item_code = s.substitute_code
                                where s.item_code = %s
                                order by coalesce(i.stock_qty, 0) > 0 desc, i.item_code""", (code,)).fetchall()
    return [Substitute(**r, stock=Stock(**r)) for r in rows]


@router.get("/item/months", response_model=list[SalesMonth], summary="An item's sales per month")
def item_months(request: Request, user: Annotated[User, Depends(require_user)], code: ItemCode) -> list[SalesMonth]:
    """The months up to the newest invoice's month, oldest first; empty for an item that did not sell."""
    with pools(request).connection(pool_for(user.role)) as conn:
        rows = conn.execute("select * from lookup.item_month where item_code = %s order by month", (code,)).fetchall()
    return [SalesMonth(**r) for r in rows]


@router.get("/item/customers", response_model=list[ItemBuyer],
            summary="Who buys an item, by number of invoices or by quantity")
def item_customers(request: Request, user: Annotated[User, Depends(require_user)], code: ItemCode,
                   by: Literal["invoices", "quantity"] = "invoices") -> list[ItemBuyer]:
    rank = RANK_COLUMN[by]
    with pools(request).connection(pool_for(user.role)) as conn:
        rows = conn.execute(f"""select k.*, c.customer_name, c.is_placeholder
                                from lookup.item_customer k
                                left join lookup.customer c on c.partner_code = k.partner_code
                                where k.item_code = %s and k.{rank} is not null
                                order by k.{rank}""", (code,)).fetchall()
    return [ItemBuyer(**r) for r in rows]


@router.get("/item/margin", response_model=ItemMargin,
            summary="An item's costs and margin: over the last year, per month and per buyer (management, finance, admin)")
def item_margin(request: Request, user: Annotated[User, Depends(require_margin)], code: ItemCode) -> ItemMargin:
    with pools(request).connection(pool_for(user.role)) as conn:
        row = conn.execute("select * from lookup_margin.item_margin where item_code = %s", (code,)).fetchone()
        months = conn.execute("select * from lookup_margin.item_month_margin where item_code = %s order by month",
                              (code,)).fetchall()
        buyers = conn.execute("select * from lookup_margin.item_customer_margin where item_code = %s", (code,)).fetchall()
    empty = dict.fromkeys(ItemMargin.model_fields.keys() - {"months", "buyers"})
    return ItemMargin(**(row or empty), months=[MarginMonth(**m) for m in months],
                      buyers=[BuyerMargin(**b) for b in buyers])
