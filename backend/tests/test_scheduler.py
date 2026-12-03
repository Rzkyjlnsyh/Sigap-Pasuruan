"""Tes pemuatan ulang jadwal scheduler tanpa restart layanan.

Scheduler dimatikan di lingkungan uji (SIGAP_SCHEDULER_ENABLED=false), jadi jalur
yang bisa diuji di sini adalah perilaku aman: `jadwal_ulang()` mengembalikan False
dan tidak melempar galat. Perilaku saat aktif dipakai di produksi (job APScheduler
didaftar ulang dari pengaturan).
"""
from __future__ import annotations

from app import scheduler


def test_jadwal_ulang_aman_saat_scheduler_mati():
    assert scheduler.jadwal_ulang() is False


def test_jadwal_ke_cron_menerima_beberapa_jam():
    cron = scheduler.jadwal_ke_cron("06:00,17:00")
    assert isinstance(cron, list) and cron, "harus menghasilkan minimal satu ekspresi cron"
    assert all(len(x.split()) == 5 for x in cron)


def test_jadwal_ke_cron_mengabaikan_masukan_rusak():
    cron = scheduler.jadwal_ke_cron("bukan-jam")
    assert isinstance(cron, list)          # tidak melempar; daftar boleh kosong
