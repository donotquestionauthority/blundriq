"""How core/db.py reaches the server: over TLS when it is remote and the DSN does not say."""

from __future__ import annotations

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict

from core import db

REMOTE = "host=db.example.org dbname=app"


@pytest.mark.parametrize(
    ("dsn", "sslmode"),
    [
        (REMOTE, "require"),
        ("hostaddr=192.0.2.7 dbname=app", "require"),
        ("host=localhost,db.example.org dbname=app", "require"),
        (f"{REMOTE} sslmode=verify-full", "verify-full"),  # stated: used as written
        (f"{REMOTE} sslmode=disable", "disable"),
        ("dbname=app", None),  # the local socket
        ("host=/var/run/postgresql dbname=app", None),
        ("host=localhost dbname=app", None),
        ("host=127.0.0.1 dbname=app", None),
    ],
)
def test_a_remote_server_is_reached_over_tls_unless_the_dsn_says_how(
    dsn: str, sslmode: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both ways in, the plain connection and the API's pool, use the same `sslmode`."""
    seen: list[str] = []
    monkeypatch.setenv("DATABASE_URL", dsn)
    monkeypatch.setattr(db, "_pool", None)
    monkeypatch.setattr(psycopg.Connection, "connect", lambda dsn, **_kw: seen.append(dsn))
    monkeypatch.setattr(db, "ConnectionPool", lambda dsn, **_kw: seen.append(dsn))
    db.connect()
    db.pool()
    assert [conninfo_to_dict(used).get("sslmode") for used in seen] == [sslmode, sslmode]
