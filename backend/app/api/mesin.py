"""API mesin ber-kunci (Bearer `sgp_...`) untuk klien eksternal — port `sigap_api.py`.

Model: klien (tenant) memegang kunci API; permintaan dari sisi server klien (bukan peramban).
Keamanan:
  * DB hanya menyimpan sidik SHA-256 kunci; kunci ditampilkan sekali saat diterbitkan.
  * Pembanding konstan-waktu per baris (lookup O(n) — jumlah klien kecil; indeks hash tersedia
    bila nanti perlu O(1): simpan awalan kunci terpisah).
  * Rate-limit 240/menit per klien; badan maks 16 KB.
  * Tenant hanya melihat/mengubah datanya sendiri (klien_id dari kunci, bukan parameter).
  * Semua operasi tulis tercatat di audit_logs (dengan identitas pengguna perantara dari header).
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as OrmSession

from app.core.audit import audit_aman
from app.core.deps import get_db_session
from app.core.rate_limit import RateLimiter
from app.db import get_db
from app.models import Klien
from app.services import exporter

router = APIRouter(prefix="/api/mesin/v1", tags=["mesin"])

_limiter = RateLimiter(maks=240, detik=60)


def kunci_baru() -> str:
    return "sgp_" + secrets.token_urlsafe(32)


def sidik(kunci: str) -> str:
    return hashlib.sha256(kunci.encode("utf-8")).hexdigest()


def klien_dari_kunci(s: OrmSession, kunci: str) -> Klien:
    if not kunci.startswith("sgp_"):
        raise HTTPException(401, "kunci API tidak sah")
    h = sidik(kunci)
    for k in s.query(Klien).filter(Klien.aktif.is_(True), Klien.api_kunci_hash.isnot(None)).all():
        if hmac.compare_digest(k.api_kunci_hash, h):
            return k
    raise HTTPException(401, "kunci API tidak sah")


def butuh_klien(authorization: str = Header(default=""), request: Request = None) -> Klien:  # type: ignore[assignment]
    kunci = authorization[7:] if authorization.startswith("Bearer ") else ""
    s = get_db().session_factory()
    try:
        k = klien_dari_kunci(s, kunci)
        if not _limiter.boleh(f"klien:{k.id}"):
            raise HTTPException(429, "terlalu banyak permintaan")
        request.state.klien_id = k.id
        return k
    finally:
        s.close()


class KlienIn(BaseModel):
    kode: str = Field(pattern=r"^[a-z0-9-]{3,40}$")
    nama: str = Field(min_length=3, max_length=160)


@router.post("/klien", dependencies=[])
def klien_tambah(badan: KlienIn, authorization: str = Header(default=""),
                 s: OrmSession = Depends(get_db_session)):
    """Pendaftaran klien baru — hanya oleh pemilik dengan kunci pemilik di header.

    Kunci pemilik = SIGAP_OWNER_API_KEY (env), terpisah dari kunci klien.
    """
    import os

    kunci_pemilik = os.environ.get("SIGAP_OWNER_API_KEY", "")
    if not kunci_pemilik or not hmac.compare_digest(authorization[7:] if authorization.startswith("Bearer ") else "",
                                                    kunci_pemilik):
        raise HTTPException(403, "hanya pemilik layanan yang dapat menambah klien")
    if s.query(Klien).filter_by(kode=badan.kode).first():
        raise HTTPException(409, f"klien {badan.kode} sudah ada")
    kunci = kunci_baru()
    k = Klien(kode=badan.kode, nama=badan.nama, api_kunci_hash=sidik(kunci), aktif=True)
    s.add(k)
    audit_aman(s, "pemilik", "klien_tambah", badan.kode, None, badan.nama)
    return {"kode": k.kode, "nama": k.nama, "kunci_api": kunci,
            "catatan": "simpan sekarang — kunci tidak ditampilkan lagi"}


@router.get("/data")
def data_klien(request: Request, k: Klien = Depends(butuh_klien), s: OrmSession = Depends(get_db_session)):
    """Muatan dasbor klien (agregat + daftar berita terpaginasi) — tanpa data internal pemilik."""
    from app.services import analytics

    return {"klien": {"kode": k.kode, "nama": k.nama},
            "ringkasan": analytics.ringkasan(s, k.id),
            "berita": analytics.daftar_berita(s, k.id, per_halaman=100)}


@router.get("/laporan")
def laporan_list(k: Klien = Depends(butuh_klien), s: OrmSession = Depends(get_db_session)):
    from app.db import iso_wib
    from app.models import Laporan

    return {"items": [{"id": r.id, "jenis": r.jenis, "judul": r.judul, "ukuran": r.ukuran,
                       "dibuat": iso_wib(r.dibuat)} for r in
                      s.query(Laporan).order_by(Laporan.dibuat.desc()).limit(60).all()]}


@router.get("/ekspor")
def ekspor(format: str = "xlsx", hari: int = 30, request: Request = None,  # type: ignore[assignment]
           k: Klien = Depends(butuh_klien), s: OrmSession = Depends(get_db_session)):
    if format not in ("xlsx", "csv"):
        raise HTTPException(400, "format harus xlsx atau csv")
    nama, jenis, data = exporter.buat(s, k, format, hari)
    audit_aman(s, f"klien:{k.kode}", "ekspor", nama, None, None, "")
    from fastapi import Response

    return Response(content=data, media_type=jenis,
                    headers={"Content-Disposition": f'attachment; filename="{re.sub(chr(34), "", nama)}"'})


class KataIn(BaseModel):
    kata: str = Field(min_length=2, max_length=60)


@router.get("/kata-kunci")
def kata_list(k: Klien = Depends(butuh_klien), s: OrmSession = Depends(get_db_session)):
    from app.models import KataKunci

    items = s.query(KataKunci).filter_by(klien_id=k.id).order_by(KataKunci.id).all()
    return {"kuota": k.kuota_kata_kunci, "terpakai": len(items),
            "items": [{"id": i.id, "kata": i.kata, "aktif": bool(i.aktif)} for i in items]}


@router.post("/kata-kunci")
def kata_tambah(badan: KataIn, request: Request, k: Klien = Depends(butuh_klien),
                s: OrmSession = Depends(get_db_session)):
    from app.db import now_utc
    from app.models import KataKunci
    from app.services.pipeline import cleaner, crawler

    if s.query(KataKunci).filter_by(klien_id=k.id).count() >= k.kuota_kata_kunci:
        raise HTTPException(409, f"kuota kata kunci habis ({k.kuota_kata_kunci})")
    kata = re.sub(r"\s+", " ", badan.kata.strip().lower())
    if not re.fullmatch(r"[0-9a-zà-ÿ .'&-]{2,60}", kata):
        raise HTTPException(400, "kata kunci tak sah")
    if s.query(KataKunci).filter_by(klien_id=k.id, kata=kata).first():
        raise HTTPException(409, "kata kunci sudah ada")
    s.add(KataKunci(klien_id=k.id, kata=kata, aktif=True, dibuat_oleh=f"klien:{k.kode}", dibuat=now_utc()))
    audit_aman(s, f"klien:{k.kode}", "tambah_kata_kunci", kata, None, None, "")
    crawler.sinkron_sumber_kata_kunci(s)
    cleaner.petakan_klien(s)
    return kata_list(k=k, s=s)


@router.delete("/kata-kunci/{kid}")
def kata_hapus(kid: int, request: Request, k: Klien = Depends(butuh_klien),
               s: OrmSession = Depends(get_db_session)):
    from app.models import KataKunci

    row = s.query(KataKunci).filter_by(id=kid, klien_id=k.id).first()
    if not row:
        raise HTTPException(404, "kata kunci tidak ditemukan")
    s.delete(row)
    audit_aman(s, f"klien:{k.kode}", "hapus_kata_kunci", row.kata, None, None, "")
    return kata_list(k=k, s=s)


# ================================================================ sinkronisasi Hub <-> Klien
@router.get("/sync/tarik")
def sync_tarik(sejak: str | None = None, limit: int = 200,
               k: Klien = Depends(butuh_klien), s: OrmSession = Depends(get_db_session)):
    """Ekspor inkremental hasil crawler khusus tenant pemegang kunci API."""
    from app.services.sync_hub import ekspor_inkremental

    return ekspor_inkremental(s, k, sejak_iso=sejak, limit=limit)


class SyncPantauanIn(BaseModel):
    kata_kunci: list[dict] = Field(default_factory=list)
    opd: list[dict] = Field(default_factory=list)
    situs_opd: list[dict] = Field(default_factory=list)
    sumber: list[dict] = Field(default_factory=list)


@router.post("/sync/pantauan")
def sync_pantauan(badan: SyncPantauanIn, k: Klien = Depends(butuh_klien), s: OrmSession = Depends(get_db_session)):
    """Terima pembaruan daftar pantauan dari server klien (menghormati kuota & moderasi Hub)."""
    from app.services.sync_hub import terima_pantauan_klien

    res = terima_pantauan_klien(s, k, badan.model_dump())
    audit_aman(s, f"klien:{k.kode}", "sync_pantauan", k.kode, None, str(res)[:160], "")
    return {"status": "sukses", **res}
