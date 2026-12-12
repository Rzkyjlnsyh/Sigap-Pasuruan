"""API Konsol Pemilik (agent.wonten.tech): multi-tenant, moderasi daftar pantauan, & kontrol mesin."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as OrmSession

from app.core.audit import audit_aman
from app.core.deps import Aktor, butuh_pemilik, get_db_session, ip_klien
from app.core.security import hash_sandi, sandi_layak
from app.db import iso_wib, now_utc
from app.models import (
    AiUsage,
    Artikel,
    ArtikelKlien,
    Cadangan,
    KataKunci,
    Klien,
    Mention,
    Opd,
    OpdSitus,
    Pengguna,
    SitusPantau,
    Sumber,
    SyncRun,
)

router = APIRouter(prefix="/api/v1/pemilik", tags=["pemilik"])


# ================================================================ ringkasan konsol
@router.get("/ringkasan")
def ringkasan_mesin(aktor: Aktor = Depends(butuh_pemilik), s: OrmSession = Depends(get_db_session)):
    """Ikhtisar menyeluruh mesin multi-tenant untuk halaman utama Konsol Pemilik."""
    from app.api.admin import _JOB
    from app.services import ai_provider
    from app.services.llm import biaya_hari_ini

    ai_row = s.execute(
        select(
            func.count(),
            func.coalesce(func.sum(AiUsage.token_masuk), 0),
            func.coalesce(func.sum(AiUsage.token_keluar), 0),
            func.coalesce(func.sum(AiUsage.biaya_idr), 0.0),
        ).where(AiUsage.status == "sukses")
    ).one()

    cadangan_terakhir = s.query(Cadangan).order_by(Cadangan.id.desc()).first()
    return {
        "klien_total": s.query(Klien).count(),
        "klien_aktif": s.query(Klien).filter(Klien.aktif.is_(True)).count(),
        "pengguna_total": s.query(Pengguna).count(),
        "artikel_total": s.query(Artikel).count(),
        "berlabel_ai": s.query(Mention).filter(Mention.model.isnot(None)).count(),
        "kata_kunci_aktif": s.query(KataKunci).filter(KataKunci.aktif.is_(True), KataKunci.dikecualikan.is_(False)).count(),
        "kata_kunci_dikecualikan": s.query(KataKunci).filter(KataKunci.dikecualikan.is_(True)).count(),
        "situs_opd_aktif": s.query(OpdSitus).filter(OpdSitus.aktif.is_(True), OpdSitus.dikecualikan.is_(False)).count(),
        "situs_opd_dikecualikan": s.query(OpdSitus).filter(OpdSitus.dikecualikan.is_(True)).count(),
        "sumber_aktif": s.query(Sumber).filter(Sumber.aktif.is_(True), Sumber.dikecualikan.is_(False)).count(),
        "sumber_dikecualikan": s.query(Sumber).filter(Sumber.dikecualikan.is_(True)).count(),
        "ai_provider": ai_provider.ringkasan(s),
        "ai": {
            "panggilan": ai_row[0],
            "token_masuk": ai_row[1],
            "token_keluar": ai_row[2],
            "biaya_total": round(float(ai_row[3] or 0.0), 2),
            "biaya_hari_ini": biaya_hari_ini(s),
        },
        "cadangan": {
            "waktu": iso_wib(cadangan_terakhir.waktu),
            "status": cadangan_terakhir.status,
            "ukuran": cadangan_terakhir.ukuran,
            "artikel": cadangan_terakhir.artikel,
        } if cadangan_terakhir else None,
        "run_terakhir": [
            {
                "id": r.id, "mulai": iso_wib(r.mulai), "selesai": iso_wib(r.selesai),
                "sumber": r.sumber, "status": r.status,
                "jumlah_masuk": r.jumlah_masuk, "jumlah_diterima": r.jumlah_diterima,
                "jumlah_gagal": r.jumlah_gagal, "pesan": r.pesan,
            }
            for r in s.query(SyncRun).order_by(SyncRun.id.desc()).limit(10).all()
        ],
        "job": _JOB,
    }


# ================================================================ manajemen klien (multi-tenant)
def _serialize_klien(s: OrmSession, k: Klien) -> dict:
    from app.models import KontenSosmed
    from app.services.konfig_klien import baca_konfig_crawler
    from app.services.llm import biaya_hari_ini
    from app.services.settings import ambang

    amb = ambang(s)
    return {
        "id": k.id,
        "kode": k.kode,
        "nama": k.nama,
        "domain": k.domain or "",
        "aktif": bool(k.aktif),
        "lisensi_mulai": k.lisensi_mulai,
        "lisensi_sampai": k.lisensi_sampai,
        "kuota_kata_kunci": k.kuota_kata_kunci,
        "kuota_sumber": k.kuota_sumber,
        "kuota_situs_opd": k.kuota_situs_opd,
        "kuota_akun": k.kuota_akun,
        "batas_biaya_ai_harian": k.batas_biaya_ai_harian,
        "biaya_ai_hari_ini": round(biaya_hari_ini(s, k.id), 2),
        "lembar_sosmed": k.lembar_sosmed or "",
        "lembar_platform": k.lembar_platform or "tiktok",
        "lembar_terakhir": iso_wib(k.lembar_terakhir),
        "meta_page_ids": k.meta_page_ids or "",
        "konfig_crawler": baca_konfig_crawler(k, amb),
        "dibuat": iso_wib(k.dibuat),
        "statistik": {
            "pengguna": s.query(Pengguna).filter(Pengguna.klien_id == k.id, Pengguna.peran != "pemilik").count(),
            "kata_kunci": s.query(KataKunci).filter(KataKunci.klien_id == k.id).count(),
            "opd": s.query(Opd).filter(Opd.klien_id == k.id, Opd.aktif.is_(True)).count(),
            "situs_opd": s.query(OpdSitus).join(Opd, Opd.id == OpdSitus.opd_id).filter(Opd.klien_id == k.id).count(),
            "sumber": s.query(Sumber).filter(Sumber.klien_id == k.id).count(),
            "artikel": s.query(ArtikelKlien).filter(ArtikelKlien.klien_id == k.id).count(),
            "sosmed": s.query(KontenSosmed).filter(KontenSosmed.klien_id == k.id).count(),
        },
    }


@router.get("/klien")
def daftar_klien(aktor: Aktor = Depends(butuh_pemilik), s: OrmSession = Depends(get_db_session)):
    semua = s.query(Klien).order_by(Klien.id).all()
    return {"items": [_serialize_klien(s, k) for k in semua]}


class KlienBaruIn(BaseModel):
    kode: str = Field(min_length=2, max_length=40)
    nama: str = Field(min_length=3, max_length=160)
    domain: str = Field(default="", max_length=120)
    lisensi_mulai: str = Field(default="2026-02-01", pattern=r"^\d{4}-\d{2}-\d{2}$")
    lisensi_sampai: str = Field(default="2027-02-28", pattern=r"^\d{4}-\d{2}-\d{2}$")
    kuota_kata_kunci: int = Field(default=30, ge=1, le=500)
    kuota_sumber: int = Field(default=25, ge=1, le=200)
    kuota_situs_opd: int = Field(default=120, ge=1, le=500)
    batas_biaya_ai_harian: float = Field(default=50000.0, ge=0, le=10_000_000)
    admin_username: str | None = Field(default=None, max_length=32)
    admin_nama: str | None = Field(default=None, max_length=60)
    admin_sandi: str | None = Field(default=None, max_length=128)


@router.post("/klien")
def tambah_klien(badan: KlienBaruIn, request: Request, aktor: Aktor = Depends(butuh_pemilik),
                 s: OrmSession = Depends(get_db_session)):
    kode = badan.kode.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,39}", kode):
        raise HTTPException(400, "Kode klien 2-40 karakter: huruf kecil, angka, atau tanda hubung.")
    if s.query(Klien).filter(Klien.kode == kode).first():
        raise HTTPException(409, f'Kode klien "{kode}" sudah dipakai.')

    admin_user = (badan.admin_username or "").strip().lower()
    if admin_user:
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,31}", admin_user):
            raise HTTPException(400, "Username admin klien 3-32 karakter (huruf kecil/angka/titik/garis bawah).")
        if s.query(Pengguna).filter(Pengguna.nama_pengguna == admin_user).first():
            raise HTTPException(409, f'Username "{admin_user}" sudah dipakai.')
        galat = sandi_layak(badan.admin_sandi or "")
        if galat:
            raise HTTPException(400, "Kata sandi admin klien: " + galat + ".")

    k = Klien(
        kode=kode,
        nama=badan.nama.strip(),
        domain=badan.domain.strip().lower(),
        aktif=True,
        lisensi_mulai=badan.lisensi_mulai,
        lisensi_sampai=badan.lisensi_sampai,
        kuota_kata_kunci=badan.kuota_kata_kunci,
        kuota_sumber=badan.kuota_sumber,
        kuota_situs_opd=badan.kuota_situs_opd,
        batas_biaya_ai_harian=badan.batas_biaya_ai_harian,
        dibuat=now_utc(),
    )
    s.add(k)
    s.flush()
    if admin_user:
        s.add(Pengguna(
            klien_id=k.id,
            nama_pengguna=admin_user,
            nama_tampil=(badan.admin_nama or f"Admin {k.nama}").strip()[:60],
            peran="admin",
            sandi_hash=hash_sandi(badan.admin_sandi or ""),
            aktif=True,
            dibuat=now_utc(),
        ))
    audit_aman(s, aktor.username, "tambah_klien", kode, None, k.nama, ip_klien(request))
    s.commit()
    return {"item": _serialize_klien(s, k), "pesan": f"Klien {k.nama} berhasil ditambahkan."}


class KlienUbahIn(BaseModel):
    nama: str | None = Field(default=None, min_length=3, max_length=160)
    domain: str | None = Field(default=None, max_length=120)
    aktif: bool | None = None
    lisensi_mulai: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    lisensi_sampai: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    kuota_kata_kunci: int | None = Field(default=None, ge=1, le=500)
    kuota_sumber: int | None = Field(default=None, ge=1, le=200)
    kuota_situs_opd: int | None = Field(default=None, ge=1, le=500)
    batas_biaya_ai_harian: float | None = Field(default=None, ge=0, le=10_000_000)
    lembar_sosmed: str | None = Field(default=None, max_length=300)
    lembar_platform: str | None = Field(default=None, max_length=120)
    meta_page_ids: str | None = Field(default=None, max_length=300)
    konfig_crawler: dict | None = None


@router.patch("/klien/{klien_id}")
def ubah_klien(klien_id: int, badan: KlienUbahIn, request: Request, aktor: Aktor = Depends(butuh_pemilik),
               s: OrmSession = Depends(get_db_session)):
    import json

    k = s.get(Klien, klien_id)
    if not k:
        raise HTTPException(404, "Klien tidak ditemukan.")
    if badan.lembar_sosmed is not None and badan.lembar_sosmed.strip():
        from app.services.connectors.muse_sheet import url_ekspor_csv

        try:
            url_ekspor_csv(badan.lembar_sosmed)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
    perubahan: list[str] = []
    if badan.konfig_crawler is not None:
        from app.services.konfig_klien import validasi_konfig_crawler

        try:
            bersih_cfg = validasi_konfig_crawler(badan.konfig_crawler)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        k.konfig_crawler = json.dumps(bersih_cfg, ensure_ascii=False)
        perubahan.append("konfig_crawler")
    for field in ("nama", "domain", "aktif", "lisensi_mulai", "lisensi_sampai",
                  "kuota_kata_kunci", "kuota_sumber", "kuota_situs_opd", "batas_biaya_ai_harian",
                  "lembar_sosmed", "lembar_platform", "meta_page_ids"):
        v = getattr(badan, field)
        if v is not None:
            if isinstance(v, str):
                v = v.strip()
            setattr(k, field, v)
            if field in ("lembar_sosmed", "lembar_platform"):
                k.lembar_hash = ""   # reset cache hash bila URL/filter diubah
            perubahan.append(f"{field}={v}")
    audit_aman(s, aktor.username, "ubah_klien", k.kode, None, ", ".join(perubahan)[:250], ip_klien(request))
    s.commit()
    return {"item": _serialize_klien(s, k), "pesan": f"Pengaturan klien {k.nama} diperbarui."}


@router.post("/klien/{klien_id}/tarik-muse")
def tarik_muse_klien(klien_id: int, request: Request, aktor: Aktor = Depends(butuh_pemilik),
                     s: OrmSession = Depends(get_db_session)):
    """Tarik spreadsheet Muse (TikTok/terkonfigurasi) langsung untuk satu klien + klasifikasi AI."""
    from app.services.connectors import ai_sosmed, muse_sheet

    k = s.get(Klien, klien_id)
    if not k:
        raise HTTPException(404, "Klien tidak ditemukan.")
    hasil = muse_sheet.jalankan_klien(s, k, paksa=True)
    if hasil.get("status") == "sukses" and hasil.get("baru", 0) > 0:
        ai_sosmed.nilai_konten_sosmed(s, klien_id=k.id)
    audit_aman(s, aktor.username, "tarik_muse", k.kode, None, str(hasil.get("status")), ip_klien(request))
    s.commit()
    return hasil


@router.post("/klien/{klien_id}/kunci-api")
def terbitkan_kunci_api(klien_id: int, request: Request, aktor: Aktor = Depends(butuh_pemilik),
                        s: OrmSession = Depends(get_db_session)):
    """Terbitkan / rotasi kunci API sinkronisasi (sgp_...) untuk server klien jarak jauh."""
    from app.api.mesin import kunci_baru, sidik

    k = s.get(Klien, klien_id)
    if not k:
        raise HTTPException(404, "Klien tidak ditemukan.")
    kunci = kunci_baru()
    k.api_kunci_hash = sidik(kunci)
    audit_aman(s, aktor.username, "terbitkan_kunci_api", k.kode, None, "rotasi sgp_***", ip_klien(request))
    s.commit()
    return {
        "klien_id": k.id,
        "kode": k.kode,
        "kunci_api": kunci,
        "pesan": "Simpan kunci ini di SIGAP_SYNC_API_KEY server klien (hanya ditampilkan sekali).",
    }


# ================================================================ integrasi Meta Graph API (terenkripsi)
@router.get("/integrasi/meta")
def status_meta(aktor: Aktor = Depends(butuh_pemilik), s: OrmSession = Depends(get_db_session)):
    from app.services import integrasi

    return integrasi.ringkasan_meta(s)


class MetaIn(BaseModel):
    ig_user_id: str = Field(default="", max_length=64)
    versi: str = Field(default="v21.0", max_length=16)
    token: str = Field(default="", max_length=400)


@router.post("/integrasi/meta")
def simpan_meta(badan: MetaIn, request: Request, aktor: Aktor = Depends(butuh_pemilik),
                s: OrmSession = Depends(get_db_session)):
    from app.services import integrasi

    res = integrasi.simpan_meta(s, badan.ig_user_id, badan.versi, badan.token.strip() or None)
    audit_aman(s, aktor.username, "ubah_integrasi_meta", badan.ig_user_id or "-", None,
               f"versi {badan.versi} · token {'diganti' if badan.token.strip() else 'dipertahankan'}", ip_klien(request))
    return res


@router.post("/integrasi/meta/uji")
def uji_meta(badan: MetaIn, request: Request, aktor: Aktor = Depends(butuh_pemilik),
             s: OrmSession = Depends(get_db_session)):
    from app.services import integrasi

    res = integrasi.uji_meta(s, badan.ig_user_id or None, badan.versi or None, badan.token.strip() or None)
    audit_aman(s, aktor.username, "uji_integrasi_meta", badan.ig_user_id or "-", None,
               "ok" if res.get("ok") else str(res.get("pesan"))[:180], ip_klien(request))
    return res


@router.delete("/integrasi/meta/token")
def hapus_token_meta(request: Request, aktor: Aktor = Depends(butuh_pemilik),
                     s: OrmSession = Depends(get_db_session)):
    from app.services import integrasi

    res = integrasi.hapus_token_meta(s)
    audit_aman(s, aktor.username, "hapus_token_meta", "meta", None, None, ip_klien(request))
    return res


# ================================================================ moderasi pantauan lintas klien (paginated)
@router.get("/pantauan")
def daftar_pantauan(
    jenis: str = "kata_kunci",
    klien_id: int | None = None,
    status: str = "semua",
    q: str = "",
    halaman: int = 1,
    per_halaman: int = 30,
    aktor: Aktor = Depends(butuh_pemilik),
    s: OrmSession = Depends(get_db_session),
):
    """Daftar pantauan seluruh klien dengan filter, pencarian, & pagination."""
    if jenis not in ("kata_kunci", "situs_opd", "sumber"):
        raise HTTPException(400, "Jenis harus kata_kunci, situs_opd, atau sumber.")
    halaman = max(1, halaman)
    per_halaman = max(5, min(per_halaman, 100))
    cari = q.strip().lower()
    peta_klien = {k.id: k.nama for k in s.query(Klien).all()}

    if jenis == "kata_kunci":
        qry = s.query(KataKunci)
        if klien_id:
            qry = qry.filter(KataKunci.klien_id == klien_id)
        if status == "dikecualikan":
            qry = qry.filter(KataKunci.dikecualikan.is_(True))
        elif status == "aktif":
            qry = qry.filter(KataKunci.aktif.is_(True), KataKunci.dikecualikan.is_(False))
        if cari:
            qry = qry.filter(KataKunci.kata.ilike(f"%{cari}%"))
        total = qry.count()
        rows = qry.order_by(KataKunci.dikecualikan.desc(), KataKunci.id.desc()).offset((halaman - 1) * per_halaman).limit(per_halaman).all()
        items = [
            {
                "id": r.id, "jenis": "kata_kunci", "klien_id": r.klien_id,
                "klien": peta_klien.get(r.klien_id, "-"),
                "judul": r.kata, "sub": f"ditambah {r.dibuat_oleh}",
                "aktif": bool(r.aktif), "dikecualikan": bool(r.dikecualikan),
                "catatan_moderasi": r.catatan_moderasi or "", "dibuat": iso_wib(r.dibuat),
            }
            for r in rows
        ]
    elif jenis == "situs_opd":
        qry = s.query(OpdSitus, Opd, SitusPantau).join(Opd, Opd.id == OpdSitus.opd_id).outerjoin(SitusPantau, SitusPantau.opd_situs_id == OpdSitus.id)
        if klien_id:
            qry = qry.filter(Opd.klien_id == klien_id)
        if status == "dikecualikan":
            qry = qry.filter(OpdSitus.dikecualikan.is_(True))
        elif status == "aktif":
            qry = qry.filter(OpdSitus.aktif.is_(True), OpdSitus.dikecualikan.is_(False))
        if cari:
            qry = qry.filter(or_(Opd.nama.ilike(f"%{cari}%"), OpdSitus.url.ilike(f"%{cari}%")))
        total = qry.count()
        rows = qry.order_by(OpdSitus.dikecualikan.desc(), OpdSitus.id.desc()).offset((halaman - 1) * per_halaman).limit(per_halaman).all()
        items = [
            {
                "id": st.id, "jenis": "situs_opd", "klien_id": opd.klien_id,
                "klien": peta_klien.get(opd.klien_id, "-"),
                "judul": opd.nama, "sub": st.url,
                "status_crawl": p.status if p else "belum_dicek",
                "aktif": bool(st.aktif), "dikecualikan": bool(st.dikecualikan),
                "catatan_moderasi": st.catatan_moderasi or "", "dibuat": iso_wib(st.dibuat),
            }
            for st, opd, p in rows
        ]
    else:
        qry = s.query(Sumber).filter(Sumber.catatan != "kata_kunci")
        if klien_id == 0:
            qry = qry.filter(Sumber.klien_id.is_(None))
        elif klien_id:
            qry = qry.filter(Sumber.klien_id == klien_id)
        if status == "dikecualikan":
            qry = qry.filter(Sumber.dikecualikan.is_(True))
        elif status == "aktif":
            qry = qry.filter(Sumber.aktif.is_(True), Sumber.dikecualikan.is_(False))
        if cari:
            qry = qry.filter(or_(Sumber.nama.ilike(f"%{cari}%"), Sumber.url.ilike(f"%{cari}%")))
        total = qry.count()
        rows = qry.order_by(Sumber.dikecualikan.desc(), Sumber.id.desc()).offset((halaman - 1) * per_halaman).limit(per_halaman).all()
        items = [
            {
                "id": r.id, "jenis": "sumber", "klien_id": r.klien_id,
                "klien": peta_klien.get(r.klien_id, "Global (Semua Klien)") if r.klien_id else "Global (Semua Klien)",
                "judul": r.nama, "sub": r.url,
                "aktif": bool(r.aktif), "dikecualikan": bool(r.dikecualikan),
                "catatan_moderasi": r.catatan_moderasi or "", "dibuat": iso_wib(r.terakhir_sync),
            }
            for r in rows
        ]

    return {
        "jenis": jenis,
        "total": total,
        "halaman": halaman,
        "per_halaman": per_halaman,
        "items": items,
    }


class ModerasiIn(BaseModel):
    dikecualikan: bool
    catatan: str = Field(default="", max_length=200)


@router.post("/pantauan/{jenis}/{item_id}/moderasi")
def moderasi_pantauan(
    jenis: str,
    item_id: int,
    badan: ModerasiIn,
    request: Request,
    aktor: Aktor = Depends(butuh_pemilik),
    s: OrmSession = Depends(get_db_session),
):
    """Kecualikan (blokir dari crawler) atau aktifkan kembali item pantauan klien."""
    catatan = badan.catatan.strip()
    if jenis == "kata_kunci":
        row = s.get(KataKunci, item_id)
        if not row:
            raise HTTPException(404, "Kata kunci tidak ditemukan.")
        row.dikecualikan = badan.dikecualikan
        row.catatan_moderasi = catatan if badan.dikecualikan else ""
        label = row.kata
        from app.services.pipeline import crawler
        crawler.sinkron_sumber_kata_kunci(s)
    elif jenis == "situs_opd":
        row = s.get(OpdSitus, item_id)
        if not row:
            raise HTTPException(404, "Website OPD tidak ditemukan.")
        row.dikecualikan = badan.dikecualikan
        row.catatan_moderasi = catatan if badan.dikecualikan else ""
        label = row.url
    elif jenis == "sumber":
        row = s.get(Sumber, item_id)
        if not row:
            raise HTTPException(404, "Sumber berita tidak ditemukan.")
        row.dikecualikan = badan.dikecualikan
        row.catatan_moderasi = catatan if badan.dikecualikan else ""
        label = row.nama
    else:
        raise HTTPException(400, "Jenis tidak dikenal.")

    aksi = "kecualikan_pantauan" if badan.dikecualikan else "aktifkan_pantauan"
    audit_aman(s, aktor.username, aksi, f"{jenis}:{label}", None, catatan or "ok", ip_klien(request))
    s.commit()
    return {"id": item_id, "jenis": jenis, "dikecualikan": badan.dikecualikan, "catatan_moderasi": row.catatan_moderasi}


# ================================================================ manajer jadwal otomatis (cron)
@router.get("/jadwal")
def daftar_jadwal(aktor: Aktor = Depends(butuh_pemilik), s: OrmSession = Depends(get_db_session)):
    from app.scheduler import daftar_jadwal_aktif

    return daftar_jadwal_aktif(s)


class JadwalIn(BaseModel):
    kunci: str = Field(min_length=7, max_length=40)
    spesifikasi: str = Field(max_length=120)


@router.post("/jadwal")
def simpan_jadwal(badan: JadwalIn, request: Request, aktor: Aktor = Depends(butuh_pemilik),
                  s: OrmSession = Depends(get_db_session)):
    from app.scheduler import KATALOG_JADWAL, daftar_jadwal_aktif, jadwal_ulang
    from app.services.settings import set_pengaturan

    kunci_sah = {x["kunci"] for x in KATALOG_JADWAL}
    if badan.kunci not in kunci_sah:
        raise HTTPException(400, f"Kunci jadwal tidak dikenal: {badan.kunci}")
    try:
        set_pengaturan(s, badan.kunci, badan.spesifikasi, aktor.username, ip_klien(request))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    s.commit()
    ulang = jadwal_ulang()
    res = daftar_jadwal_aktif(s)
    res["pesan"] = (
        f"Jadwal {badan.kunci} diperbarui dan langsung aktif di scheduler."
        if ulang
        else f"Jadwal {badan.kunci} tersimpan (scheduler akan memuat saat aktif)."
    )
    return res


# ================================================================ monitoring biaya & penggunaan AI per tenant
_LABEL_TUGAS_AI = {
    "klasifikasi_berita": "Klasifikasi & sentimen berita",
    "klasifikasi": "Klasifikasi & sentimen berita",
    "klasifikasi_sosmed": "Klasifikasi & validasi sosmed",
    "sosmed": "Klasifikasi & validasi sosmed",
    "youtube": "Analisis konten YouTube",
    "ringkasan": "Ringkasan laporan / isu",
}


@router.get("/biaya-ai")
def monitoring_biaya_ai(
    hari: int = 30,
    klien_id: int | None = None,
    aktor: Aktor = Depends(butuh_pemilik),
    s: OrmSession = Depends(get_db_session),
):
    from datetime import timedelta

    from app.services.llm import biaya_hari_ini

    hari = max(1, min(hari, 365))
    sejak = now_utc() - timedelta(days=hari)
    semua_klien = s.query(Klien).order_by(Klien.id).all()
    peta_klien = {k.id: k for k in semua_klien}

    q = s.query(AiUsage).filter(AiUsage.waktu >= sejak)
    if klien_id is not None:
        q = q.filter(AiUsage.klien_id == klien_id)
    baris = q.order_by(AiUsage.id.desc()).all()

    agregat: dict[int, dict] = {}
    for k in semua_klien:
        if klien_id is not None and k.id != klien_id:
            continue
        agregat[k.id] = {
            "klien_id": k.id,
            "kode": k.kode,
            "nama": k.nama,
            "batas_harian": float(k.batas_biaya_ai_harian),
            "biaya_hari_ini": round(biaya_hari_ini(s, k.id), 2),
            "biaya_periode": 0.0,
            "panggilan": 0,
            "item": 0,
            "token_masuk": 0,
            "token_keluar": 0,
            "per_tugas": {},
        }

    total_biaya = 0.0
    total_tm = total_tk = total_item = 0
    for r in baris:
        kid = r.klien_id or 0
        if kid not in agregat:
            agregat[kid] = {
                "klien_id": kid,
                "kode": "global",
                "nama": "Sistem / Belum Terpetakan",
                "batas_harian": 0.0,
                "biaya_hari_ini": 0.0,
                "biaya_periode": 0.0,
                "panggilan": 0,
                "item": 0,
                "token_masuk": 0,
                "token_keluar": 0,
                "per_tugas": {},
            }
        ent = agregat[kid]
        biaya_r = float(r.biaya_idr or 0.0)
        tm_r = int(r.token_masuk or 0)
        tk_r = int(r.token_keluar or 0)
        it_r = int(r.jumlah_item or 0)

        ent["biaya_periode"] = round(ent["biaya_periode"] + biaya_r, 2)
        ent["panggilan"] += 1
        ent["item"] += it_r
        ent["token_masuk"] += tm_r
        ent["token_keluar"] += tk_r

        t_key = r.tugas or "lainnya"
        t_ent = ent["per_tugas"].setdefault(
            t_key,
            {
                "tugas": t_key,
                "label": _LABEL_TUGAS_AI.get(t_key, t_key.replace("_", " ").title()),
                "panggilan": 0,
                "item": 0,
                "biaya_idr": 0.0,
            },
        )
        t_ent["panggilan"] += 1
        t_ent["item"] += it_r
        t_ent["biaya_idr"] = round(t_ent["biaya_idr"] + biaya_r, 2)

        total_biaya += biaya_r
        total_tm += tm_r
        total_tk += tk_r
        total_item += it_r

    per_klien = []
    for ent in agregat.values():
        persen = round((ent["biaya_hari_ini"] / ent["batas_harian"]) * 100, 1) if ent["batas_harian"] > 0 else 0.0
        per_klien.append({
            **{k: v for k, v in ent.items() if k != "per_tugas"},
            "persen_harian": min(100.0, persen),
            "rincian_tugas": list(ent["per_tugas"].values()),
        })

    riwayat = [
        {
            "id": r.id,
            "waktu": iso_wib(r.waktu),
            "klien_id": r.klien_id,
            "klien": peta_klien[r.klien_id].nama if r.klien_id in peta_klien else "Sistem / Global",
            "tugas": r.tugas,
            "label_tugas": _LABEL_TUGAS_AI.get(r.tugas, r.tugas),
            "model": r.model,
            "jumlah_item": r.jumlah_item,
            "token_masuk": r.token_masuk,
            "token_keluar": r.token_keluar,
            "biaya_idr": round(float(r.biaya_idr or 0.0), 2),
            "status": r.status,
            "pesan": r.pesan or "",
        }
        for r in baris[:60]
    ]

    return {
        "hari": hari,
        "ringkasan": {
            "biaya_hari_ini": round(biaya_hari_ini(s, klien_id), 2),
            "biaya_periode": round(total_biaya, 2),
            "total_panggilan": len(baris),
            "total_item": total_item,
            "total_token_masuk": total_tm,
            "total_token_keluar": total_tk,
        },
        "per_klien": per_klien,
        "riwayat": riwayat,
    }
