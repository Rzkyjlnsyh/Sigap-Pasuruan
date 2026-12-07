"""Tambah kolom konfig_crawler pada klien dan klien_id pada ai_usage.

Revision ID: e9b7c3a1f204
Revises: d8a4f1c2e710
Create Date: 2026-12-07
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e9b7c3a1f204"
down_revision = "d8a4f1c2e710"
branch_labels = None
depends_on = None


def _kolom_ada(tabel: str, kolom: str) -> bool:
    insp = sa.inspect(op.get_bind())
    return any(c["name"] == kolom for c in insp.get_columns(tabel))


def upgrade() -> None:
    if not _kolom_ada("klien", "konfig_crawler"):
        op.add_column("klien", sa.Column("konfig_crawler", sa.Text(), nullable=False, server_default="{}"))
    if not _kolom_ada("ai_usage", "klien_id"):
        op.add_column("ai_usage", sa.Column("klien_id", sa.Integer(), nullable=True))
        op.create_index("ix_ai_usage_klien_id", "ai_usage", ["klien_id"])
        # Backfill catatan historis ke klien utama (id=1) bila ada
        bind = op.get_bind()
        ada_k1 = bind.execute(sa.text("SELECT id FROM klien WHERE id = 1")).first()
        if ada_k1:
            bind.execute(sa.text("UPDATE ai_usage SET klien_id = 1 WHERE klien_id IS NULL"))


def downgrade() -> None:
    if _kolom_ada("ai_usage", "klien_id"):
        op.drop_index("ix_ai_usage_klien_id", table_name="ai_usage")
        op.drop_column("ai_usage", "klien_id")
    if _kolom_ada("klien", "konfig_crawler"):
        op.drop_column("klien", "konfig_crawler")
