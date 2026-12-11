"""One invoice with its lines, and the lines' costs and margins for the margin roles.

Invoice numbers contain a slash (VSz-2026/00101), so the number is a query parameter, not part of
the path. Opening an invoice is logged.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from api.auth import User, log_access, pools, require_margin, require_user
from api.db import pool_for
from api.models import Invoice, InvoiceLine, InvoiceSummary, LineMargin

router = APIRouter(prefix="/invoice", tags=["invoices"])

InvoiceNumber = Annotated[str, Query(min_length=1, max_length=40, description="Bizonylatszám, e.g. VSz-2026/00101")]


@router.get("", response_model=Invoice, summary="An invoice and its lines (no costs)")
def invoice(request: Request, user: Annotated[User, Depends(require_user)], number: InvoiceNumber) -> Invoice:
    with pools(request).connection(pool_for(user.role)) as conn:
        head = conn.execute("select * from lookup.customer_invoice where invoice_number = %s", (number,)).fetchone()
        if head is None:
            raise HTTPException(404, "not_found")
        lines = conn.execute("select * from lookup.invoice_line where invoice_number = %s order by line_no",
                             (number,)).fetchall()
        customer = conn.execute("select customer_name from lookup.customer where partner_code = %s",
                                (head["partner_code"],)).fetchone()
    log_access(request, user.user_id, "invoice_open", number)
    return Invoice(invoice=InvoiceSummary(**head), customer_name=customer["customer_name"] if customer else None,
                   lines=[InvoiceLine(**r) for r in lines])


@router.get("/margin", response_model=list[LineMargin],
            summary="The cost and margin of each line of an invoice (management, finance, admin)")
def invoice_margin(request: Request, user: Annotated[User, Depends(require_margin)],
                   number: InvoiceNumber) -> list[LineMargin]:
    with pools(request).connection(pool_for(user.role)) as conn:
        rows = conn.execute("select * from lookup_margin.invoice_line_margin where invoice_number = %s order by line_no",
                            (number,)).fetchall()
    return [LineMargin(**r) for r in rows]
