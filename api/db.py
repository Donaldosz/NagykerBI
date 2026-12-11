"""The API's three connection pools, one per database user (sql/026, sql/027):

  data         lookup_api          the lookup schema: what staff see
  data_margin  lookup_api_margin   lookup and lookup_margin: management, finance, admin
  app          lookup_app          accounts, sessions, access log (schema app)

Each request reads data through the pool its user's role allows (pool_for), so PostgreSQL refuses
a staff request costs and margins even if the API code asked for them.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

from api.config import MARGIN_ROLES, POOL_SIZE, POOL_TIMEOUT, Settings


class Pools:
    def __init__(self, settings: Settings):
        self._pools = {name: ConnectionPool(dsn, min_size=1, max_size=POOL_SIZE, timeout=POOL_TIMEOUT, open=False,
                                            kwargs={"autocommit": True, "row_factory": dict_row})
                       for name, dsn in settings.dsn.items()}

    def open(self) -> None:
        for pool in self._pools.values():
            pool.open(wait=False)

    def close(self) -> None:
        for pool in self._pools.values():
            pool.close()

    @contextmanager
    def connection(self, name: str) -> Iterator[psycopg.Connection]:
        """A connection of pool `name`; 503 when none frees up within POOL_TIMEOUT."""
        try:
            with self._pools[name].connection() as conn:
                yield conn
        except PoolTimeout:
            raise HTTPException(503, "busy") from None


def pool_for(role: str) -> str:
    return "data_margin" if role in MARGIN_ROLES else "data"
