"""Validasi kompatibilitas dialek PostgreSQL tanpa server.

Seluruh DDL (26 tabel) dan query inti aplikasi di-compile ke dialek postgresql
untuk memastikan tidak ada konstruksi khusus-SQLite yang bocor ke produksi.
Batas jujur: ini compile-check, bukan uji konektor penuh — uji end-to-end
dengan server PG dilakukan di VPS/Docker (PANDUAN-DEPLOY.md).
"""
from __future__ import annotations

from sqlalchemy import CreateTable, Select
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex

from app.models import Base


def test_semua_tabel_tercompile_ke_postgres():
    dialek = postgresql.dialect()
    n = 0
    for tabel in Base.metadata.sorted_tables:
        ddl = str(CreateTable(tabel).compile(dialect=dialek))
        assert "CREATE TABLE" in ddl
        n += 1
        for idx in tabel.indexes:
            str(CreateIndex(idx).compile(dialect=dialek))
    assert n >= 25, f"tabel terdeteksi hanya {n}"


def _compile_pg(q: Select) -> str:
    return str(q.compile(dialect=postgresql.dialect()))


def test_query_inti_tercompile_ke_postgres():
    """Query analitik & akses yang paling sering dipakai — pastikan SQL valid utk PG."""
    from datetime import timedelta

    from sqlalchemy import func, select

    from app.db import now_utc
    from app.models import (
        Artikel,
        ArtikelKlien,
        AuditLog,
        Klien,
        Koreksi,
        Mention,
        Peringatan,
    )

    # daftar berita terpaginasi
    _compile_pg(
        select(Artikel, Mention)
        .join(Mention, Mention.artikel_id == Artikel.id)
        .join(ArtikelKlien, ArtikelKlien.artikel_id == Artikel.id)
        .where(ArtikelKlien.klien_id == 1)
        .order_by(Artikel.tanggal.desc())
        .limit(50)
    )
    # agregasi ringkasan
    _compile_pg(
        select(Mention.sentimen, func.count())
        .join(Artikel, Artikel.id == Mention.artikel_id)
        .where(Artikel.tanggal >= "2026-01-01")
        .group_by(Mention.sentimen)
    )
    # audit terbaru
    _compile_pg(select(AuditLog).order_by(AuditLog.id.desc()).limit(200))
    # peringatan belum terkirim
    _compile_pg(
        select(Peringatan).where(
            Peringatan.terkirim.is_(None),
            Peringatan.dibuat >= now_utc() - timedelta(hours=24),
        )
    )
    # koreksi per klien
    _compile_pg(select(Koreksi).where(Koreksi.klien_id == 1, Koreksi.medan == "sentimen"))
    # klien aktif
    _compile_pg(select(Klien).where(Klien.aktif.is_(True)))
