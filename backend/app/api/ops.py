"""Operasional: isu & tindak lanjut, peringatan, laporan, ekspor, pantauan sosmed."""
from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as OrmSession

from app.core.audit import audit_aman
from app.core.deps import Aktor, aktor_saat_ini, get_db_session, ip_klien
from app.core.security import url_aman
from app.db import iso_wib, now_utc, wib
from app.models import IsuRiwayat, IsuTindak, KomentarSosmed, KontenSosmed, Laporan, Opd, Peringatan
from app.services import analytics, exporter
from app.services.settings import ambang

router = APIRouter(prefix="/api/v1", tags=["operasional"])

STATUS_ISU = ("baru", "ditinjau", "ditugaskan", "ditangani", "selesai", "diabaikan")


# ================================================================ isu & tindak lanjut
@router.get("/isu")
def daftar_isu(aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    amb = ambang(s)
    kini = wib(now_utc())
    from datetime import timedelta

    items_all = analytics._baris_artikel(s, klien_id=aktor.klien.id)
    b14 = (kini.date() - timedelta(days=14)).isoformat()
    b7 = (kini.date() - timedelta(days=7)).isoformat()
    isu = analytics.hitung_isu(items_all, amb, b14, b7)
    tindak = {t.topik: t for t in s.query(IsuTindak).filter(IsuTindak.klien_id == aktor.klien.id).all()}
    riwayat = {}
    for r in s.query(IsuRiwayat).order_by(IsuRiwayat.id.desc()).limit(500).all():
        riwayat.setdefault(r.isu_id, []).append({
            "waktu": iso_wib(r.waktu), "oleh": r.oleh, "status_lama": r.status_lama,
            "status_baru": r.status_baru, "opd_tujuan": r.opd_tujuan, "catatan": r.catatan,
            "bukti_url": r.bukti_url,
        })
    aktif = {i["topik"] for i in isu}
    out = []
    for i in isu:
        t = tindak.get(i["topik"])
        d = dict(i)
        if t:
            d["tindak"] = _tindak_dict(t, riwayat)
        out.append(d)
    for topik, t in tindak.items():
        if topik not in aktif and t.status not in ("selesai", "diabaikan"):
            out.append({"topik": topik, "tingkat": None, "jumlah": 0, "negatif": 0, "opd": t.opd_tujuan,
                        "terbaru": None, "tindak": _tindak_dict(t, riwayat)})
    return {"status": STATUS_ISU, "items": out}


def _tindak_dict(t: IsuTindak, riwayat: dict) -> dict:
    return {
        "id": t.id, "status": t.status, "tingkat": t.tingkat, "opd_tujuan": t.opd_tujuan,
        "catatan": t.catatan, "bukti_url": t.bukti_url, "diubah_oleh": t.diubah_oleh,
        "diubah": iso_wib(t.diubah), "dibuat": iso_wib(t.dibuat),
        "riwayat": riwayat.get(t.id, [])[:10],
    }


class IsuIn(BaseModel):
    topik: str = Field(min_length=1, max_length=120)
    status: str
    opd_tujuan: str = Field(default="", max_length=160)
    catatan: str = Field(default="", max_length=1000)
    bukti_url: str = Field(default="", max_length=500)


@router.post("/isu")
def simpan_isu(badan: IsuIn, request: Request, aktor: Aktor = Depends(aktor_saat_ini),
               s: OrmSession = Depends(get_db_session)):
    if not aktor.boleh_ubah("isu"):
        raise HTTPException(403, "Hanya admin atau analis yang dapat mengubah tindak lanjut isu.")
    topik = badan.topik.strip()[:120]
    if badan.status not in STATUS_ISU:
        raise HTTPException(400, "Status tidak dikenal.")
    bukti = badan.bukti_url.strip()
    if bukti and not url_aman(bukti):
        raise HTTPException(400, "Tautan bukti harus http(s).")
    if badan.status in ("selesai", "diabaikan") and not badan.catatan.strip():
        raise HTTPException(400, "Isi catatan penutupan (tindakan yang diambil / alasan diabaikan).")
    now = now_utc()
    lama = s.query(IsuTindak).filter_by(klien_id=aktor.klien.id, topik=topik).first()
    if lama:
        status_lama = lama.status
        lama.status = badan.status
        lama.opd_tujuan = re.sub(r"\s+", " ", badan.opd_tujuan).strip()[:160] or lama.opd_tujuan
        lama.catatan = badan.catatan.strip()[:1000] or lama.catatan
        lama.bukti_url = bukti or lama.bukti_url
        lama.diubah_oleh, lama.diubah = aktor.username, now
        iid = lama.id
    else:
        row = IsuTindak(klien_id=aktor.klien.id, topik=topik, status=badan.status,
                        opd_tujuan=re.sub(r"\s+", " ", badan.opd_tujuan).strip()[:160],
                        catatan=badan.catatan.strip()[:1000], bukti_url=bukti,
                        diubah_oleh=aktor.username, diubah=now, dibuat=now)
        s.add(row)
        s.flush()
        iid, status_lama = row.id, None
    s.add(IsuRiwayat(isu_id=iid, waktu=now, oleh=aktor.username, status_lama=status_lama,
                     status_baru=badan.status, opd_tujuan=badan.opd_tujuan.strip()[:160] or None,
                     catatan=badan.catatan.strip()[:1000] or None, bukti_url=bukti or None))
    audit_aman(s, aktor.username, "tindak_isu", topik, status_lama, badan.status, ip_klien(request))
    return daftar_isu(aktor=aktor, s=s)


# ================================================================ peringatan
@router.get("/peringatan")
def daftar_peringatan(aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    items = [
        {
            "id": p.id, "jenis": p.jenis, "tingkat": p.tingkat, "judul": p.judul, "isi": p.isi,
            "tautan": p.tautan, "dibuat": iso_wib(p.dibuat), "terkirim": iso_wib(p.terkirim),
            "status_kirim": p.status_kirim, "dibaca_oleh": p.dibaca_oleh, "dibaca": iso_wib(p.dibaca),
        }
        for p in s.query(Peringatan).filter(
            (Peringatan.klien_id == aktor.klien.id) | (Peringatan.klien_id.is_(None))
        ).order_by(Peringatan.id.desc()).limit(150).all()
    ]
    return {"items": items, "belum_dibaca": sum(1 for i in items if not i["dibaca"])}


@router.post("/peringatan/{pid}")
def baca(pid: int, request: Request, aktor: Aktor = Depends(aktor_saat_ini),
         s: OrmSession = Depends(get_db_session)):
    now = now_utc()
    if pid == 0:
        s.query(Peringatan).filter(
            (Peringatan.klien_id == aktor.klien.id) | (Peringatan.klien_id.is_(None)),
            Peringatan.dibaca.is_(None),
        ).update({"dibaca": now, "dibaca_oleh": aktor.username})
    else:
        p = s.query(Peringatan).filter_by(id=pid).filter(
            (Peringatan.klien_id == aktor.klien.id) | (Peringatan.klien_id.is_(None))
        ).first()
        if not p:
            raise HTTPException(404, "Peringatan tidak ditemukan.")
        p.dibaca, p.dibaca_oleh = now, aktor.username
    s.commit()
    return daftar_peringatan(aktor=aktor, s=s)


# ================================================================ laporan & ekspor
@router.get("/laporan")
def daftar_laporan(aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    items = [
        {
            "jenis": r.jenis, "periode_awal": r.periode_awal, "periode_akhir": r.periode_akhir,
            "judul": r.judul, "berkas": r.berkas, "ukuran": r.ukuran, "dibuat": iso_wib(r.dibuat),
            "dibuat_oleh": r.dibuat_oleh, "catatan": r.catatan, "id": r.id,
        }
        for r in s.query(Laporan).order_by(Laporan.dibuat.desc()).limit(60).all()
    ]
    return {"items": items}


@router.get("/laporan/{lid}/unduh")
def unduh_laporan(lid: int, aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    from pathlib import Path

    from fastapi.responses import FileResponse

    from app.config import DATA_DIR

    r = s.query(Laporan).filter_by(id=lid).first()
    if not r:
        raise HTTPException(404, "laporan tidak ditemukan")
    akar = DATA_DIR.resolve()
    mentah = (r.berkas or "").lstrip("/")
    if mentah.startswith("../data/"):
        mentah = mentah[len("../data/"):]
    p = Path(mentah)
    if not p.is_absolute():
        p = akar / p
    try:
        p_res = p.resolve()
    except OSError:
        raise HTTPException(404, "berkas laporan tidak ditemukan")
    if not p_res.is_relative_to(akar) or not p_res.is_file():
        raise HTTPException(404, "berkas laporan tidak ditemukan")
    jenis = "application/pdf" if p_res.suffix == ".pdf" else "text/html; charset=utf-8"
    return FileResponse(p_res, media_type=jenis, filename=p_res.name)


@router.get("/ekspor")
def ekspor(format: str = "xlsx", hari: int = 30, aktor: Aktor = Depends(aktor_saat_ini),
           s: OrmSession = Depends(get_db_session)):
    if format not in ("xlsx", "csv"):
        raise HTTPException(400, "format harus xlsx atau csv")
    nama, jenis, data = exporter.buat(s, aktor.klien, format, hari)
    audit_aman(s, aktor.username, "ekspor", nama, None, None, "")
    return Response(
        content=data, media_type=jenis,
        headers={"Content-Disposition": f'attachment; filename="{re.sub(r"[^A-Za-z0-9._-]", "", nama)}"'},
    )


# ================================================================ pantauan sosmed
@router.get("/sosmed")
def pantauan_sosmed(hari: int = 7, aktor: Aktor = Depends(aktor_saat_ini),
                    s: OrmSession = Depends(get_db_session)) -> dict[str, Any]:
    from collections import Counter
    from datetime import timedelta

    hari = max(1, min(hari, 90))
    sejak = (wib(now_utc()).date() - timedelta(days=hari - 1)).isoformat()
    q = (
        s.query(KontenSosmed)
        .filter(KontenSosmed.klien_id == aktor.klien.id, KontenSosmed.tanggal >= sejak)
        .order_by(KontenSosmed.waktu.desc())
        .limit(400)
    )
    items = []
    for k in q.all():
        opd_nama = None
        if k.opd_id:
            o = s.get(Opd, k.opd_id)
            opd_nama = o.nama if o else None
        items.append({
            "id": k.id, "platform": k.platform, "akun": k.akun, "nama_tampil": k.nama_tampil,
            "jenis_akun": k.jenis_akun, "opd": opd_nama, "waktu": iso_wib(k.waktu), "tanggal": k.tanggal,
            "jenis_konten": k.jenis_konten, "teks": k.teks, "tagar": k.tagar,
            "suka": k.suka, "komentar": k.komentar, "bagikan": k.bagikan, "tayang": k.tayang,
            "url": k.url, "sumber": k.sumber, "sentimen": k.sentimen, "topik": k.topik,
            "lokasi": k.lokasi, "lokasi_tag": k.lokasi_tag,
        })
    jml = lambda medan: dict(Counter((i[medan] or "-") for i in items))  # noqa: E731
    komentar = [
        {
            "platform": c.platform, "waktu": iso_wib(c.waktu), "teks": c.teks, "suka": c.suka,
            "sentimen": c.sentimen, "topik": c.topik,
        }
        for c in s.query(KomentarSosmed).filter(KomentarSosmed.klien_id == aktor.klien.id)
        .order_by(KomentarSosmed.waktu.desc()).limit(200).all()
        if c.waktu and iso_wib(c.waktu)[:10] >= sejak
    ]
    k = aktor.klien
    return {
        "hari": hari, "items": items, "komentar": komentar,
        "lembar_terakhir": iso_wib(k.lembar_terakhir), "lembar_aktif": bool(k.lembar_sosmed),
        "ringkasan": {
            "total": len(items), "platform": jml("platform"), "jenis_akun": jml("jenis_akun"),
            "sentimen": jml("sentimen"),
            "topik": Counter(i["topik"] for i in items if i["topik"]).most_common(6),
            "interaksi": sum((i["suka"] or 0) + (i["komentar"] or 0) + (i["bagikan"] or 0) for i in items),
            "komentar_negatif": sum(1 for c in komentar if c["sentimen"] == "negatif"),
        },
    }
