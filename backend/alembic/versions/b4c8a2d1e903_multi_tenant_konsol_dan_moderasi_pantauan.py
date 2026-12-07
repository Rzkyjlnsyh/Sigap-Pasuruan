"""Tambah kolom multi-tenant (kuota/lisensi/domain) dan moderasi pengecualian pantauan.

Revision ID: b4c8a2d1e903
Revises: 7f68d96645c7
Create Date: 2026-12-07 20:06:00
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b4c8a2d1e903"
down_revision = "7f68d96645c7"
branch_labels = None
depends_on = None


def _tambah_kolom(tabel: str, kolom: sa.Column) -> None:
    bind = op.get_bind()
    ada = {c["name"] for c in sa.inspect(bind).get_columns(tabel)}
    if kolom.name not in ada:
        op.add_column(tabel, kolom)


def upgrade() -> None:
    _tambah_kolom("klien", sa.Column("domain", sa.String(120), nullable=False, server_default=""))
    _tambah_kolom("klien", sa.Column("lisensi_mulai", sa.String(10), nullable=False, server_default="2026-02-01"))
    _tambah_kolom("klien", sa.Column("lisensi_sampai", sa.String(10), nullable=False, server_default="2027-02-28"))
    _tambah_kolom("klien", sa.Column("kuota_sumber", sa.Integer(), nullable=False, server_default="25"))
    _tambah_kolom("klien", sa.Column("kuota_situs_opd", sa.Integer(), nullable=False, server_default="120"))
    _tambah_kolom("klien", sa.Column("batas_biaya_ai_harian", sa.Float(), nullable=False, server_default="50000"))

    _tambah_kolom("kata_kunci", sa.Column("dikecualikan", sa.Boolean(), nullable=False, server_default=sa.false()))
    _tambah_kolom("kata_kunci", sa.Column("catatan_moderasi", sa.String(200), nullable=False, server_default=""))

    _tambah_kolom("sumber", sa.Column("klien_id", sa.Integer(), nullable=True))
    _tambah_kolom("sumber", sa.Column("dikecualikan", sa.Boolean(), nullable=False, server_default=sa.false()))
    _tambah_kolom("sumber", sa.Column("catatan_moderasi", sa.String(200), nullable=False, server_default=""))

    _tambah_kolom("opd_situs", sa.Column("dikecualikan", sa.Boolean(), nullable=False, server_default=sa.false()))
    _tambah_kolom("opd_situs", sa.Column("catatan_moderasi", sa.String(200), nullable=False, server_default=""))


def downgrade() -> None:
    for tabel, nama in (
        ("opd_situs", "catatan_moderasi"),
        ("opd_situs", "dikecualikan"),
        ("sumber", "catatan_moderasi"),
        ("sumber", "dikecualikan"),
        ("sumber", "klien_id"),
        ("kata_kunci", "catatan_moderasi"),
        ("kata_kunci", "dikecualikan"),
        ("klien", "batas_biaya_ai_harian"),
        ("klien", "kuota_situs_opd"),
        ("klien", "kuota_sumber"),
        ("klien", "lisensi_sampai"),
        ("klien", "lisensi_mulai"),
        ("klien", "domain"),
    ):
        op.drop_column(tabel, nama)
