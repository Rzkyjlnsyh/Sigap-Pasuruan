"""Koneksi basis data & utilitas waktu.

Konvensi waktu: penyimpanan memakai datetime NAIVE-UTC; penyajian/API mengembalikan
string ISO dengan offset WIB (+07:00) agar konsisten dengan zona operasional pemda.
"""
from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

WIB = timezone(timedelta(hours=7))


def now_utc() -> datetime:
    """Waktu UTC saat ini (naive — sesuai konvensi penyimpanan)."""
    return datetime.now(UTC).replace(tzinfo=None)


def wib(dt: datetime | None) -> datetime:
    """Konversi datetime apapun (naive dianggap UTC) ke WIB aware."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(WIB)


def iso_wib(dt: datetime | None) -> str:
    """Representasi ISO-8601 ber-offset +07:00 (dipakai di seluruh keluaran API)."""
    return wib(dt).isoformat(timespec="seconds") if dt else ""


def today_wib() -> str:
    return wib(now_utc()).date().isoformat()


def days_ago_wib(n: int) -> str:
    return (wib(now_utc()).date() - timedelta(days=n)).isoformat()


def parse_iso(value: str | None) -> datetime | None:
    """Parse ISO string (kompatibel dengan data lama ber-offset WIB) → naive UTC."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(UTC).replace(tzinfo=None)
    return dt


class Database:
    """Pabrik engine + session; SQLite diberi PRAGMA WAL & foreign keys."""

    def __init__(self, url: str) -> None:
        self.url = url
        kwargs: dict = {"pool_pre_ping": True}
        if url.startswith("sqlite"):
            kwargs = {"connect_args": {"timeout": 30, "check_same_thread": False}}
        self.engine: Engine = create_engine(url, **kwargs)
        if url.startswith("sqlite"):
            @event.listens_for(self.engine, "connect")
            def _sqlite_on_connect(dbapi_conn, _record):  # pragma: no cover
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA foreign_keys=ON")
                cur.execute("PRAGMA busy_timeout=30000")
                cur.close()

        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)


_db: Database | None = None


def get_db() -> Database:
    global _db
    if _db is None:
        _db = Database(get_settings().database_url)
    return _db


def session() -> Session:
    """Session lepas (untuk CLI/job scheduler). Pemanggil bertanggung jawab menutup."""
    return get_db().session_factory()


def session_scope() -> Iterator[Session]:
    """Context manager sesi dengan commit/rollback otomatis (untuk job latar)."""
    s = session()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()
