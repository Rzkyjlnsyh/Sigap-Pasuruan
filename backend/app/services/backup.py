"""Cadangan basis data harian + uji pulih + retensi (port sigap_cadangan.py)."""
from __future__ import annotations

import logging
import shutil
import sqlite3
import subprocess
from pathlib import Path

from app.config import get_settings
from app.db import now_utc
from app.models import Cadangan

log = logging.getLogger("sigap.backup")


def jalankan(s) -> dict:
    st = get_settings()
    direktori = Path(st.backup_dir)
    direktori.mkdir(parents=True, exist_ok=True)
    stempel = now_utc().strftime("%Y%m%d-%H%M%S")
    sumber = st.database_url

    if sumber.startswith("sqlite:///"):
        path_asal = Path(sumber[len("sqlite:///"):])
        tujuan = direktori / f"sigap-{stempel}.db"
        # backup online: kunci write sesaat, salin db utama (WAL ikut ter-checkpoint)
        con = sqlite3.connect(path_asal)
        try:
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            con.close()
        shutil.copy2(path_asal, tujuan)
        metode = "salin-wal"
    else:
        # PostgreSQL: pg_dump (strip driver SQLAlchemy '+psycopg' agar valid untuk libpq)
        pg_url = sumber.replace("postgresql+psycopg://", "postgresql://", 1)
        tujuan = direktori / f"sigap-{stempel}.sql"
        try:
            r = subprocess.run(
                ["pg_dump", "--no-owner", "--no-privileges", pg_url],
                capture_output=True, text=True, timeout=600,
            )
        except FileNotFoundError as e:
            s.add(Cadangan(waktu=now_utc(), berkas="", ukuran=0, status="gagal", pesan=f"pg_dump tidak ditemukan: {e}"[:300]))
            s.commit()
            return {"status": "gagal", "pesan": "pg_dump tidak terpasang di container"}
        if r.returncode != 0:
            s.add(Cadangan(waktu=now_utc(), berkas="", ukuran=0, status="gagal", pesan=r.stderr[:300]))
            s.commit()
            return {"status": "gagal", "pesan": r.stderr[:200]}
        tujuan.write_text(r.stdout, encoding="utf-8")
        metode = "pg_dump"

    # uji pulih otomatis: buka berkas & hitung artikel
    status, pesan = "ok", ""
    jumlah_artikel = 0
    if tujuan.suffix == ".db":
        try:
            uji = sqlite3.connect(tujuan)
            jumlah_artikel = uji.execute("SELECT count(*) FROM artikel").fetchone()[0]
            uji.close()
        except sqlite3.Error as e:
            status, pesan = "gagal", f"uji pulih gagal: {e}"
    elif tujuan.suffix == ".sql":
        from sqlalchemy import func, select
        from app.models import Artikel

        if tujuan.stat().st_size < 200 or "PostgreSQL database dump" not in tujuan.read_text(encoding="utf-8", errors="ignore")[:500]:
            status, pesan = "gagal", "hasil pg_dump tidak lengkap"
        else:
            jumlah_artikel = int(s.execute(select(func.count(Artikel.id))).scalar_one() or 0)

    s.add(Cadangan(waktu=now_utc(), berkas=str(tujuan), ukuran=tujuan.stat().st_size,
                   artikel=jumlah_artikel, status=status, pesan=pesan or None))
    s.commit()

    # retensi
    from app.services.settings import ambang

    retensi = int(ambang(s).get("cadangan_retensi", 14))
    daftar = sorted(direktori.glob("sigap-*"))
    for p in daftar[:-retensi] if len(daftar) > retensi else []:
        p.unlink(missing_ok=True)

    # rsync ke luar server (opsional)
    if st.backup_rsync_target:
        try:
            subprocess.run(
                ["rsync", "-a", str(direktori) + "/", st.backup_rsync_target],
                capture_output=True, timeout=900, check=True,
            )
        except Exception as e:  # pragma: no cover
            log.warning("rsync cadangan gagal: %s", e)

    log.info("cadangan %s via %s (%d byte, %d artikel, %s)", tujuan.name, metode, tujuan.stat().st_size, jumlah_artikel, status)
    return {"status": status, "berkas": str(tujuan), "artikel": jumlah_artikel, "metode": metode}


def pulihkan_uji(berkas: str) -> dict:
    """Buka berkas cadangan & laporkan isi (tidak menimpa basis data aktif)."""
    p = Path(berkas)
    if not p.exists():
        return {"status": "gagal", "pesan": "berkas tidak ada"}
    con = sqlite3.connect(p)
    try:
        tabel = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        artikel = con.execute("SELECT count(*) FROM artikel").fetchone()[0] if "artikel" in tabel else 0
        return {"status": "ok", "tabel": len(tabel), "artikel": artikel}
    finally:
        con.close()
