"""akun_sosmed pengikut_daftar dan indeks opd 2026

Revision ID: 7f68d96645c7
Revises: cc73a224feff
Create Date: 2026-12-03 00:08:50.942128

"""
from alembic import op
import sqlalchemy as sa


revision = '7f68d96645c7'
down_revision = 'cc73a224feff'
branch_labels = None
depends_on = None


def _kolom(tabel: str) -> set[str]:
    return {k["name"] for k in sa.inspect(op.get_bind()).get_columns(tabel)}


def upgrade() -> None:
    # Jumlah pengikut dari daftar resmi (Instagram/TikTok) — pembanding snapshot harian.
    if "pengikut_daftar" not in _kolom("akun_sosmed"):
        with op.batch_alter_table("akun_sosmed", schema=None) as batch_op:
            batch_op.add_column(sa.Column("pengikut_daftar", sa.Integer(), nullable=True))


def downgrade() -> None:
    if "pengikut_daftar" in _kolom("akun_sosmed"):
        with op.batch_alter_table("akun_sosmed", schema=None) as batch_op:
            batch_op.drop_column("pengikut_daftar")
