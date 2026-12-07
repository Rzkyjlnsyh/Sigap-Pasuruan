"""Konektor Google Sheet Muse (TikTok & platform terkonfigurasi) — Multi-Tenant, Anti-Duplikat, & Cached.

Fitur utama:
  * Whitelist domain ketat (hanya HTTPS docs.google.com/spreadsheets) + batas ukuran 25 MB;
  * Otomatis ekstrak doc_id & gid → unduh CSV cepat (tanpa parsing XLSX berat);
  * SHA-256 content hash cache per klien (skip instan bila sheet belum berubah);
  * Filter kolom `platform` sesuai konfigurasi klien (default: 'tiktok');
  * Cocokkan `teks + tagar + lokasi + sumber` dengan kata kunci aktif tenant (hormat `dikecualikan`);
  * Validasi tanggal asli (`waktu_posting` → WIB), sanitasi anti-CSV-injection, & UPSERT anti-duplikat;
  * Lock per klien_id (anti race condition antara cron & tombol manual).
"""
from __future__ import annotations

import csv
import hashlib
import io
import logging
import re
import threading
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy.orm import Session as OrmSession

from app.db import now_utc
from app.models import KataKunci, Klien, SyncRun
from app.services.classifier import cocok_kata_kunci, muat_gazetteer, norm
from app.services.connectors.base import (
    ItemSosmed,
    parse_angka_ringkas,
    parse_tanggal_wib,
    simpan_konten_sosmed,
)
from app.services.pipeline.cleaner import kategori_untuk_klasifikasi

log = logging.getLogger("sigap.muse")

MAKS_BYTE = 25_000_000
_DOC_RE = re.compile(r"/spreadsheets/d/([A-Za-z0-9_-]{15,})")
_GID_RE = re.compile(r"[?&#]gid=(\d+)")
_KUNCI_MAP: dict[int, threading.Lock] = {}
_KUNCI_GUARD = threading.Lock()

_LEMBAGA_RE = re.compile(r"(pemkab|pemkot|pemprov|dinas|dinkes|dukcapil|diskominfo|bpbd|rsud|puskesmas|polres|kodim|satpol|kecamatan|kabpas|pasuruankab)", re.I)
_MEDIA_RE = re.compile(r"(radar|berita|news|info|warta|times|kompas|detik|tribun|siaga|pandaan|pasuruan)", re.I)


def _kunci_klien(klien_id: int) -> threading.Lock:
    with _KUNCI_GUARD:
        if klien_id not in _KUNCI_MAP:
            _KUNCI_MAP[klien_id] = threading.Lock()
        return _KUNCI_MAP[klien_id]


def url_ekspor_csv(url: str) -> str:
    """Validasi URL Google Sheet (whitelist domain) dan ubah ke URL ekspor CSV."""
    p = urlparse((url or "").strip())
    if p.scheme != "https" or p.hostname not in ("docs.google.com",):
        raise ValueError("URL spreadsheet harus HTTPS dari docs.google.com/spreadsheets.")
    m = _DOC_RE.search(p.path)
    if not m:
        raise ValueError("ID Google Spreadsheet tidak ditemukan pada URL.")
    doc_id = m.group(1)
    mg = _GID_RE.search(url)
    gid = mg.group(1) if mg else "0"
    return f"https://docs.google.com/spreadsheets/d/{doc_id}/export?format=csv&gid={gid}"


def _jenis_akun(akun: str, sumber: str) -> str:
    if (sumber or "").strip().lower() == "akun" or _LEMBAGA_RE.search(akun or ""):
        return "resmi_opd"
    if _MEDIA_RE.search(akun or ""):
        return "media"
    return "warga"


def impor_csv_teks(
    s: OrmSession,
    klien: Klien,
    csv_teks: str,
    platform_filter: set[str] | None = None,
) -> dict[str, int]:
    """Proses teks CSV hasil ekspor Muse untuk satu klien (dipakai juga oleh unit test)."""
    diizinkan = platform_filter or {
        p.strip().lower() for p in (klien.lembar_platform or "tiktok").split(",") if p.strip()
    }
    kata_aktif = [
        r.kata
        for r in s.query(KataKunci)
        .filter(
            KataKunci.klien_id == klien.id,
            KataKunci.aktif.is_(True),
            KataKunci.dikecualikan.is_(False),
        )
        .all()
    ]
    kat = kategori_untuk_klasifikasi(s)
    gaz = muat_gazetteer()

    pembaca = csv.DictReader(io.StringIO(csv_teks.lstrip("\ufeff")))
    dibaca = lolos_platform = lolos_kata = baru_n = diperbarui_n = ditolak_tgl = 0

    for raw in pembaca:
        dibaca += 1
        baris = {
            k.strip().lower(): (v.strip() if isinstance(v, str) else "")
            for k, v in raw.items()
            if k is not None
        }
        plat = baris.get("platform", "").lower()
        if not plat or (diizinkan and plat not in diizinkan):
            continue
        lolos_platform += 1

        ext_id = baris.get("id_posting") or baris.get("url_posting")
        if not ext_id:
            continue

        # Validasi tanggal postingan asli (WIB)
        dt, tgl = parse_tanggal_wib(baris.get("waktu_posting"))
        if dt is None:
            ditolak_tgl += 1
            continue

        teks = baris.get("teks", "")
        tagar = baris.get("tagar", "")
        lokasi = baris.get("lokasi", "")
        sumber = baris.get("sumber", "")

        # Cocokkan kata kunci aktif tenant (bila tenant sudah punya kata kunci)
        if kata_aktif:
            gabungan = norm(f"{teks} {tagar} {lokasi} {sumber}")
            if not any(cocok_kata_kunci(gabungan, k) for k in kata_aktif):
                continue
        lolos_kata += 1

        akun = baris.get("akun", "")
        item = ItemSosmed(
            platform=plat,
            external_id=ext_id,
            url=baris.get("url_posting", ""),
            akun=akun,
            nama_tampil=akun,
            jenis_akun=_jenis_akun(akun, sumber),
            jenis_konten=baris.get("jenis_konten") or "video",
            teks=teks,
            tagar=tagar,
            waktu=dt,
            tanggal=tgl,
            suka=parse_angka_ringkas(baris.get("suka")),
            komentar=parse_angka_ringkas(baris.get("komentar")),
            bagikan=parse_angka_ringkas(baris.get("bagikan")),
            simpan=parse_angka_ringkas(baris.get("simpan")),
            tayang=parse_angka_ringkas(baris.get("tayang")),
            url_gambar=baris.get("url_gambar") or None,
            lokasi_tag=lokasi or None,
            sumber=f"muse:{sumber}"[:80] if sumber else "muse",
        )
        _, baru = simpan_konten_sosmed(s, klien.id, item, kat, gaz)
        if baru:
            baru_n += 1
        else:
            diperbarui_n += 1

    return {
        "dibaca": dibaca,
        "lolos_platform": lolos_platform,
        "lolos_kata": lolos_kata,
        "baru": baru_n,
        "diperbarui": diperbarui_n,
        "ditolak_tanggal": ditolak_tgl,
    }


def jalankan_klien(s: OrmSession, klien: Klien, paksa: bool = False) -> dict[str, Any]:
    """Tarik spreadsheet Muse untuk satu klien (lock anti-race + hash cache)."""
    if not (klien.lembar_sosmed or "").strip():
        return {"status": "dilewati", "pesan": "URL spreadsheet Muse belum diisi"}

    lock = _kunci_klien(klien.id)
    if not lock.acquire(blocking=False):
        return {"status": "sibuk", "pesan": f"impor Muse untuk {klien.kode} sedang berjalan"}

    run = SyncRun(mulai=now_utc(), sumber=f"muse:{klien.kode}"[:40], status="jalan")
    s.add(run)
    s.commit()
    try:
        csv_url = url_ekspor_csv(klien.lembar_sosmed)
        with httpx.Client(timeout=30.0, follow_redirects=True) as kh:
            r = kh.get(csv_url, headers={"User-Agent": "SIGAP-MuseSync/2.0"})
        if r.status_code != 200:
            raise RuntimeError(f"Google Sheets mengembalikan HTTP {r.status_code}")
        if len(r.content) > MAKS_BYTE:
            raise RuntimeError("Ukuran spreadsheet melebihi batas aman 25 MB")

        digest = hashlib.sha256(r.content).hexdigest()
        if not paksa and klien.lembar_hash == digest:
            run.selesai = now_utc()
            run.status = "sukses"
            run.pesan = "tidak ada perubahan pada spreadsheet (cache hit)"
            s.commit()
            return {"status": "cache_hit", "pesan": run.pesan, "baru": 0}

        ringkas = impor_csv_teks(s, klien, r.content.decode("utf-8-sig", "replace"))
        klien.lembar_hash = digest
        klien.lembar_terakhir = now_utc()
        run.selesai = now_utc()
        run.status = "sukses"
        run.jumlah_masuk = ringkas["lolos_platform"]
        run.jumlah_diterima = ringkas["baru"]
        run.jumlah_gagal = ringkas["ditolak_tanggal"]
        run.pesan = (
            f"platform cocok {ringkas['lolos_platform']}, kata cocok {ringkas['lolos_kata']}, "
            f"baru {ringkas['baru']}, diperbarui {ringkas['diperbarui']}"
        )
        s.commit()
        return {"status": "sukses", **ringkas}
    except Exception as e:
        run.selesai = now_utc()
        run.status = "gagal"
        run.pesan = str(e)[:300]
        s.commit()
        log.warning("impor Muse %s gagal: %s", klien.kode, e)
        return {"status": "gagal", "pesan": str(e)[:200]}
    finally:
        lock.release()


def jalankan_semua(s: OrmSession, klien_id: int | None = None, paksa: bool = False) -> dict[str, Any]:
    from app.services.konfig_klien import baca_konfig_crawler
    from app.services.settings import ambang

    amb = ambang(s)
    q = s.query(Klien).filter(Klien.aktif.is_(True))
    if klien_id:
        q = q.filter(Klien.id == klien_id)
    hasil: dict[str, Any] = {}
    for k in q.all():
        if not baca_konfig_crawler(k, amb).get("muse_aktif", True):
            continue
        if (k.lembar_sosmed or "").strip():
            hasil[k.kode] = jalankan_klien(s, k, paksa=paksa)
    return {"klien": hasil}
