"""Penjadwal (APScheduler) — pipeline, laporan, sosmed, lembar, Kabar Pagi, cadangan.

Jadwal dibaca dari tabel pengaturan (jadwal_pipeline, jadwal_laporan, ...) sehingga
admin dapat mengubahnya tanpa menyentuh systemd (perbaiki A6 repo lama).
Zona waktu job = Asia/Jakarta (WIB).
"""
from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.db import session
from app.services.settings import ambang, jadwal_ke_cron

log = logging.getLogger("sigap.scheduler")
_SCHEDULER: BackgroundScheduler | None = None


def _job(nama: str):
    """Bungkus job: buka sesi sendiri, catat kegagalan, jangan jatuhkan scheduler."""

    def _jalankan(fn):
        def _wrapper():
            s = session()
            try:
                fn(s)
            except Exception:
                log.exception("job %s gagal", nama)
            finally:
                s.close()

        return _wrapper

    return _jalankan


def _pipeline(s):
    from app.services.pipeline.runner import jalankan

    jalankan(s, aktor="jadwal")


def _laporan(s):
    from app.db import today_wib
    from app.services.reports import buat
    from app.services.settings import ambang as _amb

    amb = _amb(s)
    hari = int(today_wib()[8:10])
    buat(s, "harian", "jadwal")
    if hari == int(amb.get("laporan_bulanan_hari", 1)):
        buat(s, "bulanan", "jadwal")


def _laporan_mingguan(s):
    from app.services.reports import buat

    buat(s, "mingguan", "jadwal")


def _sosmed(s):
    from app.services.connectors import ai_sosmed, meta, muse_sheet, youtube_search
    from app.services.social_monitor import tarik

    tarik(s)
    youtube_search.jalankan(s)
    meta.jalankan(s)
    muse_sheet.jalankan_semua(s)
    ai_sosmed.nilai_konten_sosmed(s)
    from app.services.agents import jalankan as ag

    ag(s)


def _lembar(s):
    from app.services.connectors import ai_sosmed, muse_sheet

    muse_sheet.jalankan_semua(s)
    ai_sosmed.nilai_konten_sosmed(s)


def _koran(s):
    from app.services.morning_brief import jalankan as koran

    koran(s, kirim=True)


def _cadangan(s):
    from app.services.backup import jalankan as bk

    bk(s)


def _cron_mingguan(cron: str) -> str:
    """Ubah cron harian 'm j * * *' menjadi hanya hari Minggu ('m j * * sun')."""
    bagian = cron.split()
    bagian[4] = "sun"
    return " ".join(bagian)


def _pasang_job(sch: BackgroundScheduler, amb: dict) -> None:
    """Daftarkan seluruh job dari pengaturan (dipakai saat mulai & saat jadwal diubah)."""
    for cron in jadwal_ke_cron(str(amb.get("jadwal_pipeline", "06:00,17:00"))):
        sch.add_job(_job("pipeline")(_pipeline), CronTrigger.from_crontab(cron), id=f"pipeline-{cron}")
    for cron in jadwal_ke_cron(str(amb.get("jadwal_laporan", "06:20"))):
        sch.add_job(_job("laporan")(_laporan), CronTrigger.from_crontab(cron), id=f"laporan-{cron}")
        sch.add_job(_job("laporan-mingguan")(_laporan_mingguan), CronTrigger.from_crontab(_cron_mingguan(cron)),
                    id=f"laporan-mingguan-{cron}")
    for cron in jadwal_ke_cron(str(amb.get("jadwal_sosmed", "07:30,19:30"))):
        sch.add_job(_job("sosmed")(_sosmed), CronTrigger.from_crontab(cron), id=f"sosmed-{cron}")
    for cron in jadwal_ke_cron(str(amb.get("jadwal_koran", "05:00"))):
        sch.add_job(_job("koran")(_koran), CronTrigger.from_crontab(cron), id=f"koran-{cron}")
    for cron in jadwal_ke_cron(str(amb.get("jadwal_cadangan", "02:15"))):
        sch.add_job(_job("cadangan")(_cadangan), CronTrigger.from_crontab(cron), id=f"cadangan-{cron}")
    for cron in jadwal_ke_cron(str(amb.get("jadwal_lembar", "04:15,16:15"))):
        sch.add_job(_job("lembar")(_lembar), CronTrigger.from_crontab(cron), id=f"lembar-{cron}")


def mulai_scheduler() -> None:
    global _SCHEDULER
    if _SCHEDULER is not None:
        return
    s = session()
    try:
        amb = ambang(s)
    finally:
        s.close()
    sch = BackgroundScheduler(timezone="Asia/Jakarta")
    _pasang_job(sch, amb)
    sch.start()
    _SCHEDULER = sch
    log.info("scheduler siap: %d job", len(sch.get_jobs()))


def jadwal_ulang() -> bool:
    """Terapkan perubahan `jadwal_*` tanpa restart proses. False bila scheduler mati."""
    global _SCHEDULER
    if _SCHEDULER is None:
        return False
    s = session()
    try:
        amb = ambang(s)
    finally:
        s.close()
    _SCHEDULER.remove_all_jobs()
    _pasang_job(_SCHEDULER, amb)
    log.info("jadwal dimuat ulang: %d job", len(_SCHEDULER.get_jobs()))
    return True


def hentikan_scheduler() -> None:
    global _SCHEDULER
    if _SCHEDULER is not None:
        _SCHEDULER.shutdown(wait=False)
        _SCHEDULER = None
