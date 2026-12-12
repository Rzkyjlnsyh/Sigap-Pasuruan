"""Panel admin: taksonomi, sumber, pengaturan, audit, job, kesehatan sistem, biaya AI."""
from __future__ import annotations

import threading

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from app.core.audit import audit_aman, catat_audit
from app.core.deps import Aktor, aktor_saat_ini, butuh_mesin, butuh_peran, get_db_session, ip_klien
from app.core.security import url_aman
from app.db import iso_wib, now_utc
from app.models import AiUsage, AuditLog, Kategori, Mention, Pengaturan, Sumber, SyncRun
from app.services.settings import set_pengaturan, tambah_pengaturan

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

# job latar: satu job pada satu waktu (di proses ini)
_JOB = {"nama": None, "mulai": None, "selesai": None, "kode": None}
_KUNCI_JOB = threading.Lock()


def _jalankan_job(nama: str, fn, aktor: str, ip: str) -> str:
    with _KUNCI_JOB:
        if _JOB["nama"] and _JOB["kode"] is None:
            raise HTTPException(409, f"masih ada job berjalan: {_JOB['nama']}")
        _JOB.update({"nama": nama, "mulai": iso_wib(now_utc()), "selesai": None, "kode": None})

    def _kerja():
        from app.db import session

        s = session()
        try:
            catat_audit(s, aktor, "jalankan_job", nama, None, ip=ip)
            s.commit()
            kode = 0
            try:
                fn(s)
            except Exception:
                kode = 1
                raise
        finally:
            _JOB["kode"] = kode
            _JOB["selesai"] = iso_wib(now_utc())
            catat_audit(s, aktor, "job_selesai", nama, None, f"kode {kode}", ip)
            s.commit()
            s.close()

    threading.Thread(target=_kerja, daemon=True).start()
    return f"job {nama} dijalankan"


class JobIn(BaseModel):
    job: str = Field(pattern="^(pipeline|laporan|sosmed|youtube|meta|muse|lembar|cadangan|agen|klasifikasi-ulang)$")
    llm: bool = True
    semua_sumber: bool = False
    jenis: str = "harian"


@router.post("/job")
def jalankan_job(badan: JobIn, request: Request, aktor: Aktor = Depends(butuh_mesin),
                 s: OrmSession = Depends(get_db_session)):
    ip = ip_klien(request)

    def _pipeline(sesi):
        from app.config import get_settings
        if get_settings().sync_mode == "klien":
            from app.services.sync_client import sinkron_dari_hub

            sinkron_dari_hub(sesi)
            return
        from app.services.pipeline.runner import jalankan

        jalankan(sesi, panen_baru=True, pakai_llm=badan.llm, semua_sumber=badan.semua_sumber, aktor=aktor.username)

    def _klasifikasi_ulang(sesi):
        from app.services.pipeline.runner import klasifikasi_ulang

        klasifikasi_ulang(sesi, aktor.username)

    def _laporan(sesi):
        from app.services.reports import buat, buat_semua

        if badan.jenis in ("harian", "mingguan", "bulanan"):
            buat(sesi, badan.jenis, aktor.username)
        else:
            buat_semua(sesi, aktor.username)

    def _sosmed(sesi):
        from app.services.social_monitor import tarik

        tarik(sesi)

    def _youtube(sesi):
        from app.services.connectors import ai_sosmed, youtube_search

        youtube_search.jalankan(sesi)
        if badan.llm:
            ai_sosmed.nilai_konten_sosmed(sesi)

    def _meta(sesi):
        from app.services.connectors import ai_sosmed, meta

        meta.jalankan(sesi)
        if badan.llm:
            ai_sosmed.nilai_konten_sosmed(sesi)

    def _muse(sesi):
        from app.services.connectors import ai_sosmed, muse_sheet

        muse_sheet.jalankan_semua(sesi, paksa=True)
        if badan.llm:
            ai_sosmed.nilai_konten_sosmed(sesi)

    def _lembar(sesi):
        _muse(sesi)

    def _cadangan(sesi):
        from app.services.backup import jalankan as bk

        bk(sesi)

    def _agen(sesi):
        from app.services.agents import jalankan as ag

        ag(sesi)

    peta = {
        "pipeline": _pipeline, "laporan": _laporan, "sosmed": _sosmed, "youtube": _youtube,
        "meta": _meta, "muse": _muse, "lembar": _lembar, "cadangan": _cadangan, "agen": _agen,
        "klasifikasi-ulang": _klasifikasi_ulang,
    }
    pesan = _jalankan_job(badan.job, peta[badan.job], aktor.username, ip)
    return {"pesan": pesan, "job": _JOB}


@router.get("/job")
def status_job(aktor: Aktor = Depends(butuh_mesin)):
    return _JOB


# ================================================================ kategori
@router.get("/kategori")
def daftar_kategori(aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    return {
        "items": [
            {"id": k.id, "pola": k.pola, "topik": k.topik, "opd": k.opd, "sla_jam": k.sla_jam,
             "aktif": bool(k.aktif), "urutan": k.urutan, "diubah": iso_wib(k.diubah)}
            for k in s.query(Kategori).order_by(Kategori.urutan, Kategori.id).all()
        ]
    }


class KategoriIn(BaseModel):
    id: int | None = None
    topik: str = Field(min_length=2, max_length=80)
    opd: str = Field(min_length=2, max_length=120)
    sla_jam: int = Field(default=72, ge=1, le=8760)
    pola: str = Field(min_length=2)
    aktif: bool = True


@router.post("/kategori")
def simpan_kategori(badan: KategoriIn, request: Request, aktor: Aktor = Depends(butuh_mesin),
                    s: OrmSession = Depends(get_db_session)):
    import re as _re

    try:
        _re.compile(badan.pola)
    except _re.error as e:
        raise HTTPException(400, f"Pola regex tidak sah: {e}") from e
    if badan.id:
        k = s.get(Kategori, badan.id)
        if not k:
            raise HTTPException(404, "Kategori tidak ditemukan.")
        lama = f"{k.topik}|{k.opd}"
        k.topik, k.opd = badan.topik, badan.opd
        k.sla_jam, k.pola, k.aktif = badan.sla_jam, badan.pola, badan.aktif
        audit_aman(s, aktor.username, "ubah_kategori", badan.topik, lama, f"{badan.topik}|{badan.opd}", ip_klien(request))
    else:
        urut = s.query(func.coalesce(func.max(Kategori.urutan), 0) + 1).scalar()
        s.add(Kategori(pola=badan.pola, topik=badan.topik, opd=badan.opd, sla_jam=badan.sla_jam,
                       aktif=badan.aktif, urutan=urut, dibuat=now_utc(), diubah=now_utc()))
        audit_aman(s, aktor.username, "tambah_kategori", badan.topik, None, badan.opd, ip_klien(request))
    return daftar_kategori(aktor=aktor, s=s)


@router.delete("/kategori/{kid}")
def hapus_kategori(kid: int, request: Request, aktor: Aktor = Depends(butuh_mesin),
                   s: OrmSession = Depends(get_db_session)):
    k = s.get(Kategori, kid)
    if not k:
        raise HTTPException(404, "Kategori tidak ditemukan.")
    nama = k.topik
    s.delete(k)
    audit_aman(s, aktor.username, "hapus_kategori", nama, None, None, ip_klien(request))
    return daftar_kategori(aktor=aktor, s=s)


# ================================================================ sumber
@router.get("/sumber")
def daftar_sumber(aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    q = s.query(Sumber)
    if aktor.peran != "pemilik":
        q = q.filter((Sumber.klien_id.is_(None)) | (Sumber.klien_id == aktor.klien.id))
    baris = q.order_by(Sumber.jenis.desc(), Sumber.nama).all()
    terpakai = sum(1 for r in baris if r.klien_id == aktor.klien.id)
    return {
        "kuota": aktor.klien.kuota_sumber,
        "terpakai": terpakai,
        "items": [
            {
                "id": r.id, "klien_id": r.klien_id, "jenis": r.jenis, "nama": r.nama, "url": r.url,
                "aktif": bool(r.aktif), "dikecualikan": bool(r.dikecualikan),
                "catatan_moderasi": r.catatan_moderasi or "",
                "interval_jam": r.interval_jam, "terakhir_sync": iso_wib(r.terakhir_sync),
                "jumlah_terakhir": r.jumlah_terakhir, "catatan": r.catatan,
                "milik_klien": r.klien_id == aktor.klien.id,
            }
            for r in baris
        ],
    }


class SumberIn(BaseModel):
    id: int | None = None
    jenis: str = Field(pattern="^(rss|html)$")
    nama: str = Field(min_length=2, max_length=80)
    url: str = Field(min_length=8, max_length=500)
    interval_jam: int = Field(default=6, ge=1, le=720)
    aktif: bool = True


@router.post("/sumber")
def simpan_sumber(badan: SumberIn, request: Request, aktor: Aktor = Depends(butuh_peran("admin")),
                  s: OrmSession = Depends(get_db_session)):
    from app.core.audit import cek_url_eksternal

    if not url_aman(badan.url):
        raise HTTPException(400, "Alamat harus http(s).")
    cek_url_eksternal(badan.url)
    if badan.id:
        r = s.get(Sumber, badan.id)
        if not r:
            raise HTTPException(404, "Sumber tidak ditemukan.")
        if aktor.peran != "pemilik" and r.klien_id != aktor.klien.id:
            raise HTTPException(403, "Sumber global hanya dapat diubah dari Konsol Pengelola.")
        lama = r.url
        r.jenis, r.nama = badan.jenis, badan.nama
        r.url, r.interval_jam, r.aktif = badan.url, badan.interval_jam, badan.aktif
        audit_aman(s, aktor.username, "ubah_sumber", badan.nama, lama, badan.url, ip_klien(request))
    else:
        if aktor.peran != "pemilik":
            n = s.query(Sumber).filter(Sumber.klien_id == aktor.klien.id).count()
            if n >= aktor.klien.kuota_sumber:
                raise HTTPException(409, f"Kuota sumber berita habis ({aktor.klien.kuota_sumber}).")
        if s.query(Sumber).filter(Sumber.nama == badan.nama).first():
            raise HTTPException(409, f'Sumber "{badan.nama}" sudah ada.')
        s.add(Sumber(
            klien_id=None if aktor.peran == "pemilik" else aktor.klien.id,
            jenis=badan.jenis, nama=badan.nama, url=badan.url, aktif=badan.aktif,
            interval_jam=badan.interval_jam,
            catatan="ditambah dari konsol" if aktor.peran == "pemilik" else f"ditambah {aktor.klien.kode}",
        ))
        audit_aman(s, aktor.username, "tambah_sumber", badan.nama, None, badan.url, ip_klien(request))
    return daftar_sumber(aktor=aktor, s=s)


@router.delete("/sumber/{sid}")
def hapus_sumber(sid: int, request: Request, aktor: Aktor = Depends(butuh_peran("admin")),
                 s: OrmSession = Depends(get_db_session)):
    r = s.get(Sumber, sid)
    if not r:
        raise HTTPException(404, "Sumber tidak ditemukan.")
    if aktor.peran != "pemilik" and r.klien_id != aktor.klien.id:
        raise HTTPException(403, "Sumber global hanya dapat dihapus dari Konsol Pengelola.")
    nama = r.nama
    s.delete(r)
    audit_aman(s, aktor.username, "hapus_sumber", nama, None, None, ip_klien(request))
    return daftar_sumber(aktor=aktor, s=s)


class UjiSumberIn(BaseModel):
    id: int


@router.post("/sumber/uji")
def uji_sumber(badan: UjiSumberIn, request: Request, aktor: Aktor = Depends(butuh_peran("admin")),
               s: OrmSession = Depends(get_db_session)):
    from app.services.pipeline.crawler import tarik_sumber

    r = s.get(Sumber, badan.id)
    if not r:
        raise HTTPException(404, "Sumber tidak ditemukan.")
    from app.core.audit import cek_url_eksternal

    cek_url_eksternal(r.url)
    h = tarik_sumber(r, jeda_detik=0.0)
    audit_aman(s, aktor.username, "uji_sumber", r.nama, None,
               f"HTTP {h.kode} · {len(h.items)} item {h.galat or ''}", ip_klien(request))
    return {"kode": h.kode, "jumlah": len(h.items), "galat": h.galat}


# ================================================================ website OPD
@router.get("/situs-opd")
def daftar_situs_opd(aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    """Status pantau semua website resmi OPD (tabel opd_situs + situs_pantau)."""
    from app.services import situs_opd

    return situs_opd.daftar(s, aktor.klien.id)


class SitusBaruIn(BaseModel):
    opd_id: int
    nama: str = Field(min_length=2, max_length=120)
    url: str = Field(min_length=8, max_length=300)
    jenis: str = Field(default="utama", max_length=20)


@router.post("/situs-opd")
def tambah_situs_opd(badan: SitusBaruIn, request: Request, aktor: Aktor = Depends(butuh_peran("admin")),
                     s: OrmSession = Depends(get_db_session)):
    """Tambah website resmi OPD milik tenant (kuota anti-spam + validasi SSRF)."""
    from app.models import Opd, OpdSitus, SitusPantau
    from app.services import situs_opd

    from app.core.audit import cek_url_eksternal

    url = badan.url.strip()
    if not url_aman(url):
        raise HTTPException(400, "Alamat website harus diawali http(s).")
    cek_url_eksternal(url)
    opd = s.query(Opd).filter_by(id=badan.opd_id, klien_id=aktor.klien.id, aktif=True).first()
    if opd is None:
        raise HTTPException(404, "OPD tidak ditemukan pada tenant Anda.")
    n = s.query(OpdSitus).join(Opd, Opd.id == OpdSitus.opd_id).filter(Opd.klien_id == aktor.klien.id).count()
    if n >= aktor.klien.kuota_situs_opd:
        raise HTTPException(409, f"Kuota website OPD habis ({aktor.klien.kuota_situs_opd}).")
    if s.query(OpdSitus).filter_by(opd_id=opd.id, url=url).first():
        raise HTTPException(409, "Website tersebut sudah terdaftar untuk OPD ini.")
    baru = OpdSitus(opd_id=opd.id, nama=badan.nama.strip(), url=url, jenis=badan.jenis.strip() or "utama", aktif=True)
    s.add(baru)
    s.flush()
    s.add(SitusPantau(opd_situs_id=baru.id, status="belum_dicek"))
    audit_aman(s, aktor.username, "tambah_situs_opd", opd.nama, None, url, ip_klien(request))
    s.commit()
    return situs_opd.daftar(s, aktor.klien.id)


class SitusIn(BaseModel):
    aktif: bool


@router.post("/situs-opd/{situs_id}")
def ubah_situs_opd(situs_id: int, badan: SitusIn, request: Request,
                   aktor: Aktor = Depends(butuh_peran("admin")),
                   s: OrmSession = Depends(get_db_session)):
    from app.models import Opd, OpdSitus

    situs = (
        s.query(OpdSitus).join(Opd, Opd.id == OpdSitus.opd_id)
        .filter(OpdSitus.id == situs_id, Opd.klien_id == aktor.klien.id).first()
    )
    if situs is None:
        raise HTTPException(404, "Website OPD tidak ditemukan.")
    situs.aktif = badan.aktif
    audit_aman(s, aktor.username, "ubah_situs_opd", situs.url, None,
               "aktif" if badan.aktif else "nonaktif", ip_klien(request))
    s.commit()
    return {"id": situs.id, "aktif": bool(situs.aktif)}


@router.post("/situs-opd/{situs_id}/uji")
def uji_situs_opd(situs_id: int, request: Request, aktor: Aktor = Depends(butuh_peran("admin")),
                  s: OrmSession = Depends(get_db_session)):
    """Baca satu website sekarang juga (tombol \"Uji\" di panel Sumber)."""
    from app.models import Opd, OpdSitus, SitusPantau
    from app.services import situs_opd

    baris = (
        s.query(OpdSitus, SitusPantau, Opd)
        .join(SitusPantau, SitusPantau.opd_situs_id == OpdSitus.id)
        .join(Opd, Opd.id == OpdSitus.opd_id)
        .filter(OpdSitus.id == situs_id, Opd.klien_id == aktor.klien.id).first()
    )
    if baris is None:
        raise HTTPException(404, "Website OPD tidak ditemukan.")
    situs, pantau, opd = baris
    hasil = situs_opd.baca_situs(situs.url, opd.nama)
    situs_opd.simpan_status(s, pantau, hasil)
    s.commit()
    audit_aman(s, aktor.username, "uji_situs_opd", situs.url, None,
               f"{hasil.status} HTTP {hasil.http} · {len(hasil.item)} terbitan", ip_klien(request))
    return {
        "status": hasil.status, "http": hasil.http, "tls_sah": hasil.tls_sah,
        "pesan": hasil.pesan, "jumlah": len(hasil.item),
        "contoh": hasil.item[:5],
    }


# ================================================================ penyedia AI
@router.get("/ai")
def konfigurasi_ai(aktor: Aktor = Depends(butuh_mesin), s: OrmSession = Depends(get_db_session)):
    """Ringkasan penyedia AI aktif (kunci disamarkan)."""
    from app.services import ai_provider

    return ai_provider.ringkasan(s)


class AIIn(BaseModel):
    url: str = Field(min_length=8, max_length=300)
    model: str = Field(min_length=1, max_length=80)
    kunci: str = Field(default="", max_length=300)   # kosong = pertahankan yang tersimpan


@router.post("/ai")
def simpan_ai(badan: AIIn, request: Request, aktor: Aktor = Depends(butuh_mesin),
              s: OrmSession = Depends(get_db_session)):
    from app.core.security import url_aman
    from app.services import ai_provider

    if not url_aman(badan.url):
        raise HTTPException(400, "Alamat API harus http(s).")
    hasil = ai_provider.simpan(s, badan.url, badan.model, badan.kunci.strip() or None)
    audit_aman(s, aktor.username, "ubah_penyedia_ai", badan.model, None,
               f"{badan.url} · kunci {'diganti' if badan.kunci else 'dipertahankan'}", ip_klien(request))
    return hasil


@router.delete("/ai/kunci")
def hapus_kunci_ai(request: Request, aktor: Aktor = Depends(butuh_mesin),
                   s: OrmSession = Depends(get_db_session)):
    from app.services import ai_provider

    hasil = ai_provider.hapus_kunci(s)
    audit_aman(s, aktor.username, "hapus_kunci_ai", "penyedia AI", None, None, ip_klien(request))
    return hasil


class AIUjiIn(BaseModel):
    url: str | None = Field(default=None, max_length=300)
    model: str | None = Field(default=None, max_length=80)
    kunci: str | None = Field(default=None, max_length=300)


@router.post("/ai/uji")
def uji_ai(badan: AIUjiIn, request: Request, aktor: Aktor = Depends(butuh_mesin),
           s: OrmSession = Depends(get_db_session)):
    """Uji koneksi ke penyedia AI memakai nilai yang dikirim (belum tentu tersimpan)."""
    from app.services import ai_provider

    hasil = ai_provider.uji(s, badan.url, badan.model, badan.kunci)
    audit_aman(s, aktor.username, "uji_penyedia_ai", badan.model or "-", None,
               "ok" if hasil.get("ok") else str(hasil.get("pesan"))[:200], ip_klien(request))
    return hasil


# ================================================================ pengaturan
@router.get("/pengaturan")
def daftar_pengaturan(aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    from app.services.settings import PENGATURAN_AWAL, kunci_tersembunyi

    ada = {p.kunci: p for p in s.query(Pengaturan).all()}
    items = []
    # Sertakan semua kunci dari DB yang tidak tersembunyi + pastikan kunci baru di PENGATURAN_AWAL ikut muncul
    dilihat: set[str] = set()
    for p in sorted(ada.values(), key=lambda x: (x.kategori, x.kunci)):
        if kunci_tersembunyi(p.kunci):
            continue
        dilihat.add(p.kunci)
        items.append({
            "kunci": p.kunci, "nilai": p.nilai, "jenis": p.jenis, "kategori": p.kategori,
            "catatan": p.catatan, "diperbarui": iso_wib(p.diperbarui),
        })
    for kunci, nilai, jenis, kategori, catatan in PENGATURAN_AWAL:
        if kunci in dilihat or kunci_tersembunyi(kunci):
            continue
        items.append({
            "kunci": kunci, "nilai": nilai, "jenis": jenis, "kategori": kategori,
            "catatan": catatan, "diperbarui": "",
        })
    items.sort(key=lambda x: (x["kategori"], x["kunci"]))
    return {"items": items}


class SetIn(BaseModel):
    kunci: str = Field(min_length=2, max_length=40)
    nilai: str = Field(min_length=0, max_length=200)


@router.post("/pengaturan")
def simpan(nilai_in: SetIn, request: Request, aktor: Aktor = Depends(butuh_mesin),
           s: OrmSession = Depends(get_db_session)):
    from app.services.settings import KUNCI_RAHASIA_PREFIX

    if any(nilai_in.kunci.startswith(p) for p in KUNCI_RAHASIA_PREFIX):
        raise HTTPException(403, "Kunci kredensial terenkripsi hanya boleh diubah lewat panel AI & Integrasi.")
    try:
        set_pengaturan(s, nilai_in.kunci, nilai_in.nilai, aktor.username, ip_klien(request))
    except KeyError:
        raise HTTPException(404, f"pengaturan tidak dikenal: {nilai_in.kunci}") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    s.commit()
    pesan = f"{nilai_in.kunci} diperbarui. Berlaku pada pipeline berikutnya."
    if nilai_in.kunci.startswith("jadwal_"):
        from app.scheduler import jadwal_ulang

        if jadwal_ulang():
            pesan = f"{nilai_in.kunci} diperbarui dan jadwal dijalankan ulang sekarang."
    return {"pesan": pesan}


class TambahSetIn(BaseModel):
    kunci: str = Field(min_length=2, max_length=40)
    nilai: str = Field(max_length=200)
    jenis: str = Field(default="teks", pattern="^(teks|angka|benar_salah)$")
    kategori: str = Field(default="umum", max_length=20)
    catatan: str = Field(default="", max_length=200)


@router.post("/pengaturan/baru")
def tambah(badan: TambahSetIn, request: Request, aktor: Aktor = Depends(butuh_mesin),
           s: OrmSession = Depends(get_db_session)):
    try:
        tambah_pengaturan(s, badan.kunci, badan.nilai, badan.jenis, badan.kategori, badan.catatan)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    audit_aman(s, aktor.username, "tambah_pengaturan", badan.kunci, None, badan.nilai, ip_klien(request))
    return daftar_pengaturan(aktor=aktor, s=s)


# ================================================================ audit & kesehatan
@router.get("/audit")
def audit(batas: int = 200, aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    batas = max(1, min(batas, 500))
    from app.core.audit import verifikasi_audit

    rantai = verifikasi_audit(s)
    return {
        "rantai_sah": rantai["sah"],
        "items": [
            {"waktu": iso_wib(r.waktu), "aktor": r.aktor, "aksi": r.aksi, "entitas": r.entitas,
             "nilai_lama": r.nilai_lama, "nilai_baru": r.nilai_baru, "ip": r.ip}
            for r in s.query(AuditLog).order_by(AuditLog.id.desc()).limit(batas).all()
        ]
    }


@router.get("/kesehatan")
def kesehatan(aktor: Aktor = Depends(butuh_mesin), s: OrmSession = Depends(get_db_session)):
    from app.services.llm import biaya_hari_ini

    ai = s.execute(
        select(func.count(), func.coalesce(func.sum(AiUsage.token_masuk), 0),
               func.coalesce(func.sum(AiUsage.token_keluar), 0), func.coalesce(func.sum(AiUsage.biaya_idr), 0.0))
        .where(AiUsage.status == "sukses")
    ).one()
    return {
        "artikel": _hitung_tabel(s, "artikel"),
        "mentions": _hitung_tabel(s, "mentions"),
        "berlabel_ai": s.query(Mention).filter(Mention.model.isnot(None)).count(),
        "negatif": s.query(Mention).filter(Mention.sentimen == "negatif").count(),
        "sumber_aktif": s.query(Sumber).filter(Sumber.aktif.is_(True)).count(),
        "kategori_aktif": s.query(Kategori).filter(Kategori.aktif.is_(True)).count(),
        "laporan": _hitung_tabel(s, "laporan"),
        "ai": {
            "panggilan": ai[0], "token_masuk": ai[1], "token_keluar": ai[2],
            "biaya_total": round(ai[3], 2), "biaya_hari_ini": biaya_hari_ini(s),
        },
        "run_terakhir": [
            {"mulai": iso_wib(r.mulai), "selesai": iso_wib(r.selesai), "status": r.status,
             "jumlah_masuk": r.jumlah_masuk, "jumlah_diterima": r.jumlah_diterima, "pesan": r.pesan}
            for r in s.query(SyncRun).order_by(SyncRun.id.desc()).limit(8).all()
        ],
        "job": _JOB,
    }


def _hitung_tabel(s: OrmSession, nama: str) -> int:
    # whitelist tabel — nama bukan input bebas (S608)
    _TABEL_SAH = {"artikel", "mentions", "laporan", "audit_logs", "sumber", "klien", "pengguna"}
    if nama not in _TABEL_SAH:
        raise ValueError(f"tabel tidak sah: {nama}")
    from sqlalchemy import text

    return s.execute(text(f"SELECT count(*) FROM {nama}")).scalar() or 0
