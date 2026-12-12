"""Penjadwal (APScheduler) — pipeline, laporan, sosmed, lembar, Kabar Pagi, cadangan.

Mendukung jam harian (06:00,17:00), interval berkala (every:30m / every:2h),
ekspresi crontab 5-kolom (cron:0 */2 * * *), atau pause (off).
Zona waktu job = Asia/Jakarta (WIB).
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.db import WIB, session
from app.services.settings import ambang, jadwal_ke_cron, parse_spesifikasi_jadwal

log = logging.getLogger("sigap.scheduler")
_SCHEDULER: BackgroundScheduler | None = None
_LOCK = threading.Lock()

KATALOG_JADWAL: list[dict[str, str]] = [
    {
        "id": "pipeline",
        "kunci": "jadwal_pipeline",
        "nama": "Pipeline Berita & Website OPD",
        "deskripsi": "Menarik berita media online + website OPD seluruh klien, klasifikasi AI, dan deteksi isu.",
        "bawaan": "06:00,17:00",
    },
    {
        "id": "sosmed",
        "kunci": "jadwal_sosmed",
        "nama": "Crawler Media Sosial (YouTube, Meta, Muse)",
        "deskripsi": "Menarik YouTube Video & Shorts, Meta (IG/FB), Google Sheet Muse TikTok, klasifikasi AI, dan agen peringatan.",
        "bawaan": "07:30,19:30",
    },
    {
        "id": "lembar",
        "kunci": "jadwal_lembar",
        "nama": "Impor TikTok (Spreadsheet Muse)",
        "deskripsi": "Sinkronisasi khusus Google Sheet Muse tiap klien + klasifikasi AI konten baru.",
        "bawaan": "04:15,16:15",
    },
    {
        "id": "koran",
        "kunci": "jadwal_koran",
        "nama": "Ringkasan Kabar Pagi",
        "deskripsi": "Menyusun dan mengirim ringkasan pagi otomatis ke kanal notifikasi yang aktif.",
        "bawaan": "05:00",
    },
    {
        "id": "laporan",
        "kunci": "jadwal_laporan",
        "nama": "Laporan PDF Otomatis",
        "deskripsi": "Membangun laporan PDF harian (+ mingguan setiap Minggu, + bulanan sesuai tanggal bulanan).",
        "bawaan": "06:20",
    },
    {
        "id": "cadangan",
        "kunci": "jadwal_cadangan",
        "nama": "Cadangan Database Otomatis",
        "deskripsi": "Backup penuh PostgreSQL (pg_dump) dan pembersihan arsip lama sesuai retensi.",
        "bawaan": "02:15",
    },
]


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


def _sinkron_hub(s):
    from app.services.sync_client import sinkron_dari_hub

    sinkron_dari_hub(s)


def _cron_mingguan(cron: str) -> str:
    bagian = cron.split()
    bagian[4] = "sun"
    return " ".join(bagian)


_FUNGSI_JOB = {
    "pipeline": _pipeline,
    "laporan": _laporan,
    "sosmed": _sosmed,
    "koran": _koran,
    "cadangan": _cadangan,
    "lembar": _lembar,
}


def _pasang_satu(sch: BackgroundScheduler, jid: str, spec: str) -> None:
    try:
        parsed = parse_spesifikasi_jadwal(spec)
    except ValueError as e:
        log.warning("spesifikasi jadwal %s tidak sah (%s): %s", jid, spec, e)
        return
    if parsed["mode"] == "off":
        return
    fn = _FUNGSI_JOB[jid]
    if parsed["mode"] == "interval":
        sch.add_job(
            _job(jid)(fn),
            IntervalTrigger(minutes=int(parsed["menit"]), timezone="Asia/Jakarta"),
            id=f"{jid}-interval",
            replace_existing=True,
        )
        return
    for idx, cron in enumerate(parsed["crons"]):
        sch.add_job(
            _job(jid)(fn),
            CronTrigger.from_crontab(cron, timezone="Asia/Jakarta"),
            id=f"{jid}-{idx}-{cron}",
            replace_existing=True,
        )
        if jid == "laporan" and parsed["mode"] == "harian":
            sch.add_job(
                _job("laporan-mingguan")(_laporan_mingguan),
                CronTrigger.from_crontab(_cron_mingguan(cron), timezone="Asia/Jakarta"),
                id=f"laporan-mingguan-{idx}-{cron}",
                replace_existing=True,
            )


def _pasang_job(sch: BackgroundScheduler, amb: dict) -> None:
    """Daftarkan seluruh job dari pengaturan (dipakai saat mulai & saat jadwal diubah)."""
    from app.config import get_settings

    st = get_settings()
    if st.sync_mode == "klien":
        # Mode server klien (mis. 172.26.25.113): tarik hasil crawler dari Hub,
        # tetap jalankan laporan, Kabar Pagi, dan cadangan database lokal.
        menit = max(5, int(st.sync_interval_minutes or 15))
        sch.add_job(
            _job("sync-hub")(_sinkron_hub),
            IntervalTrigger(minutes=menit, timezone="Asia/Jakarta"),
            id="sync-hub-interval",
            replace_existing=True,
        )
        for item in KATALOG_JADWAL:
            if item["id"] in ("laporan", "koran", "cadangan"):
                spec = str(amb.get(item["kunci"], item["bawaan"]))
                _pasang_satu(sch, item["id"], spec)
        return

    for item in KATALOG_JADWAL:
        spec = str(amb.get(item["kunci"], item["bawaan"]))
        _pasang_satu(sch, item["id"], spec)


def mulai_scheduler() -> None:
    global _SCHEDULER
    with _LOCK:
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
    """Terapkan perubahan `jadwal_*` tanpa restart proses (thread-safe)."""
    global _SCHEDULER
    with _LOCK:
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


def daftar_jadwal_aktif(s) -> dict[str, Any]:
    """Kembalikan status real-time seluruh jadwal otomatis termasuk next_run_time WIB dari APScheduler."""
    amb = ambang(s)
    berjalan = _SCHEDULER is not None and _SCHEDULER.running
    peta_next: dict[str, datetime] = {}
    if berjalan and _SCHEDULER is not None:
        for job in _SCHEDULER.get_jobs():
            if not job.next_run_time:
                continue
            prefix = job.id.split("-", 1)[0]
            if prefix == "laporan" and job.id.startswith("laporan-mingguan"):
                continue
            nxt = job.next_run_time
            if nxt.tzinfo is None:
                nxt = nxt.replace(tzinfo=timezone.utc)
            nxt_wib = nxt.astimezone(WIB)
            if prefix not in peta_next or nxt_wib < peta_next[prefix]:
                peta_next[prefix] = nxt_wib

    items = []
    for meta in KATALOG_JADWAL:
        spec = str(amb.get(meta["kunci"], meta["bawaan"])).strip()
        try:
            parsed = parse_spesifikasi_jadwal(spec)
            mode = parsed["mode"]
        except ValueError:
            mode = "tidak_valid"
        nxt = peta_next.get(meta["id"])
        items.append({
            "id": meta["id"],
            "kunci": meta["kunci"],
            "nama": meta["nama"],
            "deskripsi": meta["deskripsi"],
            "spesifikasi": spec or "off",
            "mode": mode,
            "aktif": mode != "off" and mode != "tidak_valid",
            "berjalan_berikutnya": nxt.isoformat(timespec="seconds") if nxt else None,
        })
    return {"scheduler_aktif": berjalan, "zona_waktu": "Asia/Jakarta (WIB)", "items": items}


def hentikan_scheduler() -> None:
    global _SCHEDULER
    with _LOCK:
        if _SCHEDULER is not None:
            _SCHEDULER.shutdown(wait=False)
            _SCHEDULER = None
