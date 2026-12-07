"""Tambah kolom lembar_platform, lembar_hash, dan meta_page_ids pada tabel klien.

Revision ID: d8a4f1c2e710
Revises: b4c8a2d1e903
Create Date: 2026-12-07 21:13:00
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d8a4f1c2e710"
down_revision = "b4c8a2d1e903"
branch_labels = None
depends_on = None


def _tambah_kolom(tabel: str, kolom: sa.Column) -> None:
    bind = op.get_bind()
    ada = {c["name"] for c in sa.inspect(bind).get_columns(tabel)}
    if kolom.name not in ada:
        op.add_column(tabel, kolom)


def upgrade() -> None:
    _tambah_kolom("klien", sa.Column("lembar_platform", sa.String(120), nullable=False, server_default="tiktok"))
    _tambah_kolom("klien", sa.Column("lembar_hash", sa.String(64), nullable=False, server_default=""))
    _tambah_kolom("klien", sa.Column("meta_page_ids", sa.String(300), nullable=False, server_default=""))


def downgrade() -> None:
    for nama in ("meta_page_ids", "lembar_hash", "lembar_platform"):
        op.drop_column("klien", nama)
