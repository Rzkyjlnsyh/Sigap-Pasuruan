"""CLI SIGAP — init DB, seed, buat pengguna, jalankan job manual.

Pemakaian:
  python -m app.cli init-db
  python -m app.cli buat-pengguna admin --peran admin --tampil "Admin Diskominfo"
  python -m app.cli pipeline [--tanpa-llm] [--semua-sumber]
  python -m app.cli laporan --jenis harian
  python -m app.cli sosmed | youtube | lembar | koran --kirim | cadangan | agen
"""
from __future__ import annotations

import argparse
import getpass
import sys

from app.core.security import hash_sandi, sandi_layak
from app.db import get_db, session
from app.models import Base, Pengguna


def _minta_sandi() -> str:
    s = getpass.getpass("Sandi baru: ")
    if getpass.getpass("Ulangi sandi: ") != s:
        sys.exit("sandi tidak sama")
    galat = sandi_layak(s)
    if galat:
        sys.exit(galat)
    return s


def cmd_init_db() -> None:
    db = get_db()
    Base.metadata.create_all(db.engine)
    s = session()
    try:
        from app.seed.seed import jalankan as seed

        seed(s)
        print("[db] skema siap di", get_db().url)
    finally:
        s.close()


def cmd_buat_pengguna(nama: str, peran: str, tampil: str) -> None:
    cmd_init_db()
    s = session()
    try:
        nama = nama.strip().lower()
        if s.query(Pengguna).filter(Pengguna.nama_pengguna == nama).first():
            sys.exit(f"pengguna {nama} sudah ada — pakai perintah ganti-sandi")
        klien = s.query(__import__("app.models", fromlist=["Klien"]).Klien).first()
        if klien is None:
            sys.exit("belum ada klien — jalankan init-db dahulu")
        from app.db import now_utc

        s.add(Pengguna(klien_id=klien.id, nama_pengguna=nama, nama_tampil=tampil or nama,
                       peran=peran, sandi_hash=hash_sandi(_minta_sandi()), aktif=True, dibuat=now_utc()))
        from app.core.audit import catat_audit

        catat_audit(s, "cli", "tambah_pengguna", nama, None, peran)
        s.commit()
        print(f"pengguna {nama} ({peran}) ditambahkan")
    finally:
        s.close()


def cmd_ganti_sandi(nama: str) -> None:
    s = session()
    try:
        p = s.query(Pengguna).filter(Pengguna.nama_pengguna == nama.strip().lower()).first()
        if not p:
            sys.exit(f"pengguna {nama} tidak ada")
        p.sandi_hash = hash_sandi(_minta_sandi())
        p.gagal, p.kunci_sampai = 0, None
        from app.models import Sesi

        s.query(Sesi).filter(Sesi.pengguna_id == p.id).delete()
        s.commit()
        print(f"sandi {p.nama_pengguna} diganti; semua sesinya diakhiri")
    finally:
        s.close()


def cmd_daftar_pengguna() -> None:
    s = session()
    try:
        for p in s.query(Pengguna).order_by(Pengguna.id).all():
            print(f"{p.nama_pengguna:<20} {p.peran:<9} {'aktif' if p.aktif else 'NONAKTIF'}")
    finally:
        s.close()


def _dengan_sesi(fn) -> None:
    s = session()
    try:
        fn(s)
    finally:
        s.close()


def main() -> None:
    ap = argparse.ArgumentParser(description="CLI SIGAP Pasuruan")
    sub = ap.add_subparsers(dest="perintah")

    sub.add_parser("init-db")
    bp = sub.add_parser("buat-pengguna")
    bp.add_argument("nama")
    bp.add_argument("--peran", default="analis", choices=("admin", "analis", "operator", "pimpinan", "opd"))
    bp.add_argument("--tampil", default="")
    gs = sub.add_parser("ganti-sandi")
    gs.add_argument("nama")
    sub.add_parser("daftar-pengguna")

    pp = sub.add_parser("pipeline")
    pp.add_argument("--tanpa-llm", action="store_true")
    pp.add_argument("--semua-sumber", action="store_true")
    pp.add_argument("--klasifikasi-ulang", action="store_true")
    lp = sub.add_parser("laporan")
    lp.add_argument("--jenis", choices=("harian", "mingguan", "bulanan"), default="harian")
    sub.add_parser("sosmed")
    yt = sub.add_parser("youtube")
    yt.add_argument("--klien")
    lm = sub.add_parser("lembar")
    lm.add_argument("--klien")
    lm.add_argument("--berkas")
    kn = sub.add_parser("koran")
    kn.add_argument("--klien")
    kn.add_argument("--kirim", action="store_true")
    sub.add_parser("cadangan")
    sub.add_parser("agen")

    a = ap.parse_args()
    if a.perintah == "init-db":
        cmd_init_db()
    elif a.perintah == "buat-pengguna":
        cmd_buat_pengguna(a.nama, a.peran, a.tampil)
    elif a.perintah == "ganti-sandi":
        cmd_ganti_sandi(a.nama)
    elif a.perintah == "daftar-pengguna":
        cmd_daftar_pengguna()
    elif a.perintah == "pipeline":
        def _j(s):
            from app.services.pipeline.runner import jalankan

            hasil = jalankan(s, pakai_llm=not a.tanpa_llm, semua_sumber=a.semua_sumber,
                             klas_ulang=a.klasifikasi_ulang, aktor="cli")
            print(hasil)
        _dengan_sesi(_j)
    elif a.perintah == "laporan":
        def _j(s):
            from app.services.reports import buat

            print(buat(s, a.jenis, "cli"))
        _dengan_sesi(_j)
    elif a.perintah == "sosmed":
        def _j(s):
            from app.services.social_monitor import tarik

            print(tarik(s))
        _dengan_sesi(_j)
    elif a.perintah == "youtube":
        def _j(s):
            from app.services.youtube import jalankan

            print(jalankan(s, a.klien))
        _dengan_sesi(_j)
    elif a.perintah == "lembar":
        def _j(s):
            from app.services.sheet_import import jalankan_impor

            jalankan_impor(s, a.klien, a.berkas)
        _dengan_sesi(_j)
    elif a.perintah == "koran":
        def _j(s):
            from app.services.morning_brief import jalankan as koran

            koran(s, a.klien, kirim=a.kirim)
        _dengan_sesi(_j)
    elif a.perintah == "cadangan":
        def _j(s):
            from app.services.backup import jalankan as bk

            print(bk(s))
        _dengan_sesi(_j)
    elif a.perintah == "agen":
        def _j(s):
            from app.services.agents import jalankan as ag

            print("peringatan baru:", ag(s))
        _dengan_sesi(_j)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
