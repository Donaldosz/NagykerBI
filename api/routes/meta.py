"""Health, freshness and the lookup's window.

health       no login, no data: is the API up and does its database answer? (Docker's healthcheck)
freshness    how current each source is, for the UI's "as of" notes and its warning when a source
             is older than the limit in the source_freshness seed — compared at the time of the request
date-window  how long the lookup's windows are (lookup.date_window), for the pages' labels
"""
from __future__ import annotations

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from api.auth import User, pools, require_user, settings
from api.db import pool_for
from api.models import DateWindow, Health, SourceFreshness

router = APIRouter(tags=["meta"])


@router.get("/health", response_model=Health, summary="Is the API up and its database reachable (no login)")
def health(request: Request):
    try:
        with pools(request).connection("app") as conn:
            conn.execute("select 1")
    except Exception:          # noqa: BLE001  (any failure means not healthy; the log has the detail)
        return JSONResponse({"status": "unavailable"}, status_code=503)
    return Health(status="ok")


@router.get("/freshness", response_model=list[SourceFreshness], summary="How current each data source is")
def freshness(request: Request, user: Annotated[User, Depends(require_user)]) -> list[SourceFreshness]:
    now = settings(request).clock()
    with pools(request).connection(pool_for(user.role)) as conn:
        rows = conn.execute("select * from lookup.freshness order by source_id").fetchall()
    return [SourceFreshness(**r, is_stale=None if r["max_age_days"] is None or r["newest_data"] is None
                            else r["newest_data"] < now - timedelta(days=r["max_age_days"]))
            for r in rows]


@router.get("/date-window", response_model=DateWindow, summary="How long the lookup's windows are, for the labels")
def date_window(request: Request, user: Annotated[User, Depends(require_user)]) -> DateWindow:
    with pools(request).connection(pool_for(user.role)) as conn:
        row = conn.execute("select * from lookup.date_window").fetchone()
    return DateWindow(**row)
