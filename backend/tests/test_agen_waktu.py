"""Regresi: agen kesehatan wajib tahan kolom DB naive-UTC vs `kini` aware-WIB.

Bug yang dicegah: `TypeError: can't compare offset-naive and offset-aware datetimes`
membuat SELURUH `agents.jalankan()` berhenti di agen pertama, sehingga peringatan
krisis/kepatuhan/pagi tidak pernah terbentuk setelah pipeline pertama menyentuh
`sumber.terakhir_sync`.
"""
from __future__ import annotations

from datetime import timedelta

from app.db import now_utc, session, wib
from app.models import Peringatan, Sumber
from app.services.agents import agen_kesehatan
from app.services.settings import ambang


def _siapkan_sumber(menit_lalu: int):
    """Set `terakhir_sync` satu sumber aktif = N menit lalu (naive UTC, seperti di DB)."""
    s = session()
    sm = s.query(Sumber).filter(Sumber.aktif.is_(True)).first()
    assert sm is not None, "seed wajib menyediakan minimal satu sumber aktif"
    sm.terakhir_sync = now_utc() - timedelta(minutes=menit_lalu)
    s.commit()
    return s, sm


def test_agen_kesehatan_tidak_melempar_dengan_terakhir_sync_naive(client):
    """Dulu: TypeError → seluruh agen berhenti. Sekarang: sumber basi jadi peringatan."""
    s, _ = _siapkan_sumber(menit_lalu=60 * 24 * 30)
    try:
        n = agen_kesehatan(s, ambang(s), wib(now_utc()))
        s.commit()
        assert n >= 1, "sumber basi harus menghasilkan peringatan kesehatan"
    finally:
        s.close()


def test_agen_kesehatan_tidak_menuduh_sumber_yang_baru_sinkron(client):
    """Sumber yang baru sinkron tidak boleh masuk daftar 'macet'."""
    s, _ = _siapkan_sumber(menit_lalu=5)
    try:
        # semua sumber aktif dibuat baru sinkron — kalau ada satu saja yang None, ia memang macet
        for lain in s.query(Sumber).filter(Sumber.aktif.is_(True)).all():
            lain.terakhir_sync = now_utc() - timedelta(minutes=5)
        s.query(Peringatan).delete()
        s.commit()
        n = agen_kesehatan(s, ambang(s), wib(now_utc()))
        s.commit()
        assert n == 0
    finally:
        s.close()
