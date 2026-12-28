"""One connection helper for the whole application. One role, no RLS.

`connect()` opens a plain psycopg connection from the DSN in core/secrets.py.
`pool()` returns a process-wide connection pool for the API. Nothing here runs
at import time; a module that imports `core.db` does not open a connection.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

from core import secrets

_pool: ConnectionPool[psycopg.Connection[DictRow]] | None = None

_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


def _dsn() -> str:
    """The DSN from core/secrets.py, asking for TLS when it states no `sslmode` and the server is
    reached over a network: libpq's own default, `prefer`, goes on in plaintext when TLS is refused.
    A stated `sslmode` (`verify-full`, say) is used as written, and a local server needs none."""
    dsn = secrets.database().database_url
    params = conninfo_to_dict(dsn)
    hosts = [h for key in ("host", "hostaddr") for h in str(params.get(key) or "").split(",") if h]
    if "sslmode" in params or all(h in _LOCAL_HOSTS or h.startswith("/") for h in hosts):
        return dsn
    return make_conninfo(dsn, sslmode="require")


def connect(*, autocommit: bool = False) -> psycopg.Connection[DictRow]:
    """A fresh connection with dict rows. Caller owns the transaction and closes it."""
    return psycopg.Connection[DictRow].connect(_dsn(), autocommit=autocommit, row_factory=dict_row)


def pool() -> ConnectionPool[psycopg.Connection[DictRow]]:
    """Lazily created pool for the API process (min 1, max 4: Supabase free tier is small)."""
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            _dsn(),
            connection_class=psycopg.Connection[DictRow],
            min_size=1,
            max_size=4,
            kwargs={"row_factory": dict_row},
            open=True,
        )
    return _pool


def close_pool() -> None:
    """Close the API's pool if one was opened, and forget it. Its worker threads are joined
    here, while the interpreter is still running; left to the garbage collector at exit they
    cannot be (Python 3.14 refuses to join threads during finalization)."""
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def transaction() -> Generator[psycopg.Connection[DictRow]]:
    """Pooled connection that commits on success and rolls back on any exception."""
    with pool().connection() as conn:
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
