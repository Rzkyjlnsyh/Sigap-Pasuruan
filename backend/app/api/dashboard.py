"""Endpoint dasbor: ringkasan, berita, koreksi label, akurasi, peta, rekap OPD."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as OrmSession

from app.config import DATA_DIR, get_settings
from app.core.audit import audit_aman
from app.core.deps import Aktor, aktor_saat_ini, get_db_session, ip_klien
from app.db import now_utc
from app.db import wib as wib_now
from app.models import ArtikelKlien, Kategori, Koreksi
from app.services import analytics
from app.services.classifier import muat_gazetteer

router = APIRouter(prefix="/api/v1", tags=["dasbor"])


@router.get("/ringkasan")
def ringkasan(aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    return analytics.ringkasan(s, aktor.klien.id)


@router.get("/nav-badges")
def nav_badges(aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    """Badge ringan untuk sidebar — satu panggilan, hitungan saja."""
    from datetime import timedelta

    from app.models import Laporan, Peringatan, Sumber
    from app.services.settings import ambang

    kini = wib_now(now_utc())
    peringatan_baru = (
        s.query(Peringatan)
        .filter(
            (Peringatan.klien_id == aktor.klien.id) | (Peringatan.klien_id.is_(None)),
            Peringatan.dibaca.is_(None),
        )
        .count()
    )
    sejak14 = (kini.date() - timedelta(days=13)).isoformat()
    items = analytics._baris_artikel(s, klien_id=aktor.klien.id, sejak=sejak14)
    isu_aktif = len(analytics.hitung_isu(
        items, ambang(s),
        (kini.date() - timedelta(days=14)).isoformat(),
        (kini.date() - timedelta(days=7)).isoformat(),
    ))
    return {
        "peringatan_baru": peringatan_baru,
        "isu": isu_aktif,
        "berita": len(items),
        "sumber": s.query(Sumber).filter(Sumber.aktif.is_(True)).count(),
        "laporan": s.query(Laporan).count(),
    }


@router.get("/lisensi")
def lisensi(aktor: Aktor = Depends(aktor_saat_ini)):
    """Periode lisensi langganan per-tenant (multi-klien), fallback ke env bila kosong."""
    from datetime import date

    st = get_settings()
    kini = wib_now(now_utc()).date()
    k = aktor.klien
    try:
        mulai = date.fromisoformat(k.lisensi_mulai) if k.lisensi_mulai else st.lisensi_mulai
    except ValueError:
        mulai = st.lisensi_mulai
    try:
        sampai = date.fromisoformat(k.lisensi_sampai) if k.lisensi_sampai else st.lisensi_sampai
    except ValueError:
        sampai = st.lisensi_sampai
    return {
        "klien": k.nama or st.lisensi_klien,
        "mulai": mulai.isoformat(),
        "sampai": sampai.isoformat(),
        "hari_tersisa": (sampai - kini).days,
        "aktif": bool(k.aktif) and (mulai <= kini <= sampai),
    }


@router.get("/berita")
def berita(
    halaman: int = 1,
    per_halaman: int = 50,
    topik: str | None = None,
    sentimen: str | None = None,
    lokasi: str | None = None,
    q: str | None = None,
    aktor: Aktor = Depends(aktor_saat_ini),
    s: OrmSession = Depends(get_db_session),
):
    if per_halaman < 1 or per_halaman > 200:
        raise HTTPException(400, "per_halaman 1-200")
    return analytics.daftar_berita(s, aktor.klien.id, halaman=halaman, per_halaman=per_halaman,
                                   topik=topik, sentimen=sentimen, lokasi=lokasi, q=q)


@router.get("/berita/{artikel_id}")
def detail_berita(artikel_id: int, aktor: Aktor = Depends(aktor_saat_ini),
                  s: OrmSession = Depends(get_db_session)):
    d = analytics.detail_berita(s, aktor.klien.id, artikel_id)
    if d is None:
        raise HTTPException(404, "Berita tidak ditemukan.")
    return d


class KoreksiIn(BaseModel):
    artikel_id: int
    medan: str = Field(pattern="^(sentimen|topik|lokasi)$")
    nilai: str = Field(default="", max_length=120)


@router.post("/koreksi")
def koreksi(badan: KoreksiIn, request: Request, aktor: Aktor = Depends(aktor_saat_ini),
            s: OrmSession = Depends(get_db_session)):
    if not aktor.boleh_ubah("koreksi"):
        raise HTTPException(403, "Peran Anda tidak boleh mengoreksi label.")
    ada = (
        s.query(ArtikelKlien)
        .filter(ArtikelKlien.artikel_id == badan.artikel_id, ArtikelKlien.klien_id == aktor.klien.id)
        .first()
    )
    if not ada:
        raise HTTPException(404, "Berita tidak ditemukan.")
    nilai = badan.nilai.strip()
    if badan.medan == "sentimen" and nilai not in ("positif", "netral", "negatif", ""):
        raise HTTPException(400, "Sentimen: positif, netral, atau negatif (kosong = label benar).")
    if badan.medan == "topik":
        sah = nilai == "" or nilai == "Lain-lain / belum terklasifikasi" or s.query(Kategori).filter(Kategori.topik == nilai).first()
        if not sah:
            raise HTTPException(400, "Topik tidak ada di taksonomi.")
    if badan.medan == "lokasi":
        _, kec, _ = muat_gazetteer()
        if nilai and nilai not in kec.values():
            raise HTTPException(400, "Lokasi harus nama kecamatan, atau kosong bila tidak jelas.")
    from app.db import now_utc
    from app.models import Mention

    m = s.query(Mention).filter(Mention.artikel_id == badan.artikel_id).first()
    mesin = (getattr(m, badan.medan) or "") if m else ""
    row = (
        s.query(Koreksi)
        .filter_by(klien_id=aktor.klien.id, artikel_id=badan.artikel_id, medan=badan.medan)
        .first()
    )
    if row:
        row.nilai_baru, row.oleh, row.waktu = nilai, aktor.username, now_utc()
    else:
        s.add(Koreksi(klien_id=aktor.klien.id, artikel_id=badan.artikel_id, medan=badan.medan,
                      nilai_mesin=mesin, sumber_mesin="ai" if (m and m.model) else "leksikon",
                      nilai_baru=nilai, oleh=aktor.username, waktu=now_utc()))
    audit_aman(s, aktor.username, "koreksi_" + badan.medan, str(badan.artikel_id), mesin, nilai, ip_klien(request))
    return analytics.akurasi(s, aktor.klien.id)


@router.get("/akurasi")
def akurasi(aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    return analytics.akurasi(s, aktor.klien.id)


@router.get("/peta")
def peta(hari: int = 30, aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    hari = max(1, min(hari, 365))
    return analytics.peta_data(s, aktor.klien.id, hari)


@router.get("/peta/geojson")
def geojson(aktor: Aktor = Depends(aktor_saat_ini)):
    """Batas wilayah (GeoJSON lokal — tanpa CDN)."""
    from fastapi.responses import FileResponse

    p = DATA_DIR / "pasuruan-peta.json"
    if not p.exists():
        raise HTTPException(404, "berkas peta belum tersedia (jalankan scripts/prepare_data.py)")
    return FileResponse(p, media_type="application/json", filename="pasuruan-peta.json")


@router.get("/wilayah")
def wilayah(aktor: Aktor = Depends(aktor_saat_ini)):
    w, _, _ = muat_gazetteer()
    return w


@router.get("/opd/rekap")
def rekap(hari: int = 30, aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    return {"hari": hari, "items": analytics.rekap_opd(s, aktor.klien.id, hari)}
