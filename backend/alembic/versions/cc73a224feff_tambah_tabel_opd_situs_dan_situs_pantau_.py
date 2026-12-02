"""tambah tabel opd_situs dan situs_pantau untuk pantau website OPD 2026

Revision ID: cc73a224feff
Revises: 2e91fd894062
Create Date: 2026-12-01 12:59:57.544677

"""
from alembic import op
import sqlalchemy as sa

revision = 'cc73a224feff'
down_revision = '2e91fd894062'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # opd_situs: website resmi per OPD (bisa >1 per OPD, mis. website + blog + subdomain)
    op.create_table(
        'opd_situs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('opd_id', sa.Integer(), sa.ForeignKey('opd.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('nama', sa.String(120), nullable=False),          # nama tampil (mis. 'Portal Resmi', 'Blog Dinas')
        sa.Column('url', sa.String(300), nullable=False),           # basis URL (harus http/https)
        sa.Column('jenis', sa.String(20), default='utama'),         # utama | blog | subdomain | lain
        sa.Column('aktif', sa.Boolean(), default=True, nullable=False),
        sa.Column('catatan', sa.String(200), default=''),
        sa.Column('dibuat', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('opd_id', 'url', name='uq_opd_situs_url'),
    )
    with op.batch_alter_table('opd_situs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_opd_situs_opd_id'), ['opd_id'], unique=False)

    # situs_pantau: status monitoring tiap website OPD (hasil crawl berkala)
    op.create_table(
        'situs_pantau',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('opd_situs_id', sa.Integer(), sa.ForeignKey('opd_situs.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('status', sa.String(20), default='belum_dicek'),  # aktif | tanpa_berita | galat | tidak_terjangkau | dialihkan | belum_dicek
        sa.Column('http', sa.Integer(), default=0),
        sa.Column('tls_sah', sa.Boolean(), default=True),
        sa.Column('terakhir_cek', sa.DateTime()),
        sa.Column('terbit_terakhir', sa.String(10)),                # YYYY-MM-DD (WIB) artikel terbaru yg terbaca
        sa.Column('jumlah_terbaca', sa.Integer(), default=0),
        sa.Column('pesan', sa.String(300), default=''),
        sa.Column('dibuat', sa.DateTime(), nullable=False),
        sa.Column('diubah', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('opd_situs_id', name='uq_situs_pantau'),
    )
    with op.batch_alter_table('situs_pantau', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_situs_pantau_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_situs_pantau_terakhir_cek'), ['terakhir_cek'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('situs_pantau', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_situs_pantau_terakhir_cek'))
        batch_op.drop_index(batch_op.f('ix_situs_pantau_status'))
    with op.batch_alter_table('opd_situs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_opd_situs_opd_id'))
    op.drop_table('situs_pantau')
    op.drop_table('opd_situs')