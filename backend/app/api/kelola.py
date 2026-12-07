"""Pengelolaan pantauan: kata kunci, akun sosmed, OPD, kanal notifikasi (RBAC admin)."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as OrmSession

from app.core.audit import audit_aman
from app.core.deps import Aktor, aktor_saat_ini, get_db_session, ip_klien
from app.core.security import url_aman
from app.db import iso_wib
from app.models import AkunSosmed, KataKunci, Opd
from app.services.social_monitor import DIDUKUNG, normal_url, normal_username, urai_alamat

router = APIRouter(prefix="/api/v1", tags=["kelola"])

JENIS_OPD = ("Pemkab", "Dinas", "Badan", "Bagian Setda", "Kecamatan", "RSUD", "Kelurahan", "Lainnya")
POLA_KANAL = {
    "email": r"[^@\s,;]+@[^@\s,;]+\.[A-Za-z]{2,}",
    "telegram": r"-?\d{5,20}",
    "wa": r"\+?\d{9,15}",
    "koran_telegram": r"-?\d{5,20}",
}


# ================================================================ kata kunci
def _daftar_kata(s: OrmSession, aktor: Aktor) -> dict:

    from app.models import Artikel, ArtikelKlien
    from app.services.classifier import cocok_kata_kunci, norm

    items = [
        {
            "id": r.id, "kata": r.kata, "aktif": bool(r.aktif),
            "dikecualikan": bool(r.dikecualikan), "catatan_moderasi": r.catatan_moderasi or "",
            "dibuat_oleh": r.dibuat_oleh, "dibuat": iso_wib(r.dibuat),
        }
        for r in s.query(KataKunci).filter(KataKunci.klien_id == aktor.klien.id).order_by(KataKunci.id).all()
    ]
    teks = [
        norm(f"{a.judul or ''} {a.ringkas or ''}")
        for a in s.query(Artikel).join(ArtikelKlien, ArtikelKlien.artikel_id == Artikel.id)
        .filter(ArtikelKlien.klien_id == aktor.klien.id).all()
    ]
    from app.services.settings import ambang

    for it in items:
        it["jumlah_artikel"] = sum(1 for t in teks if cocok_kata_kunci(t, it["kata"]))
    return {"kuota": aktor.klien.kuota_kata_kunci, "terpakai": len(items), "items": items,
            "jadwal": ambang(s).get("jadwal_pipeline")}


@router.get("/kata-kunci")
def daftar_kata(aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    return _daftar_kata(s, aktor)


class KataIn(BaseModel):
    kata: str = Field(min_length=2, max_length=60)


@router.post("/kata-kunci")
def tambah_kata(badan: KataIn, request: Request, aktor: Aktor = Depends(aktor_saat_ini),
                s: OrmSession = Depends(get_db_session)):
    if not aktor.boleh_ubah("kata-kunci"):
        raise HTTPException(403, "Peran Anda tidak boleh mengubah kata kunci.")
    k = re.sub(r"\s+", " ", badan.kata.strip().lower())
    if not (2 <= len(k) <= 60) or not re.fullmatch(r"[0-9a-zà-ÿ .'&-]+", k):
        raise HTTPException(400, "Kata kunci 2-60 karakter: huruf, angka, spasi, tanda hubung.")
    n = s.query(KataKunci).filter(KataKunci.klien_id == aktor.klien.id).count()
    if n >= aktor.klien.kuota_kata_kunci:
        raise HTTPException(409, f"Kuota kata kunci habis ({aktor.klien.kuota_kata_kunci}).")
    if s.query(KataKunci).filter_by(klien_id=aktor.klien.id, kata=k).first():
        raise HTTPException(409, f'Kata kunci "{k}" sudah ada.')
    from app.db import now_utc

    s.add(KataKunci(klien_id=aktor.klien.id, kata=k, aktif=True, dibuat_oleh=aktor.username, dibuat=now_utc()))
    audit_aman(s, aktor.username, "tambah_kata_kunci", k, None, None, ip_klien(request))
    _sinkron(s, aktor)
    return _daftar_kata(s, aktor)


@router.delete("/kata-kunci/{kid}")
def hapus_kata(kid: int, request: Request, aktor: Aktor = Depends(aktor_saat_ini),
               s: OrmSession = Depends(get_db_session)):
    if not aktor.boleh_ubah("kata-kunci"):
        raise HTTPException(403, "Peran Anda tidak boleh mengubah kata kunci.")
    r = s.query(KataKunci).filter_by(id=kid, klien_id=aktor.klien.id).first()
    if not r:
        raise HTTPException(404, "Kata kunci tidak ditemukan.")
    s.delete(r)
    audit_aman(s, aktor.username, "hapus_kata_kunci", r.kata, None, None, ip_klien(request))
    _sinkron(s, aktor)
    return _daftar_kata(s, aktor)


def _sinkron(s: OrmSession, aktor: Aktor) -> None:
    """Perbarui tabel sumber & pemetaan arsip setelah kata kunci berubah."""
    from app.services.pipeline import cleaner, crawler

    crawler.sinkron_sumber_kata_kunci(s)
    cleaner.petakan_klien(s)


# ================================================================ akun sosmed
def _daftar_akun(s: OrmSession, aktor: Aktor) -> dict:
    items = [
        {
            "id": a.id, "platform": a.platform, "username": a.username, "url": a.url,
            "aktif": bool(a.aktif), "asal": a.asal, "opd_id": a.opd_id, "opd": a.opd.nama if a.opd_id else None,
            "status_terakhir": a.status_terakhir, "pesan_terakhir": a.pesan_terakhir,
            "terakhir_sync": iso_wib(a.terakhir_sync),
        }
        for a in s.query(AkunSosmed).filter(AkunSosmed.klien_id == aktor.klien.id).all()
    ]
    items.sort(key=lambda x: (x["opd"] is None, x["opd"] or "", x["platform"]))
    return {"kuota": aktor.klien.kuota_akun, "terpakai": len(items), "items": items,
            "kemampuan_platform": DIDUKUNG}


@router.get("/akun")
def daftar_akun(aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    return _daftar_akun(s, aktor)


class AkunIn(BaseModel):
    alamat: str = Field(default="", max_length=200)
    platform: str | None = Field(default=None, max_length=12)
    username: str | None = Field(default=None, max_length=60)
    opd_id: int | None = None


@router.post("/akun")
def tambah_akun(badan: AkunIn, request: Request, aktor: Aktor = Depends(aktor_saat_ini),
                s: OrmSession = Depends(get_db_session)):
    if not aktor.boleh_ubah("akun"):
        raise HTTPException(403, "Peran Anda tidak boleh mengubah akun pantauan.")
    alamat = badan.alamat.strip()
    a = urai_alamat(alamat)
    if not a and badan.platform in ("instagram", "tiktok", "youtube", "facebook", "x") and re.fullmatch(
        r"@?[A-Za-z0-9_.-]{2,60}", alamat
    ):
        u = normal_username(badan.platform, alamat)
        a = (badan.platform, u, normal_url(badan.platform, u))
    if not a:
        raise HTTPException(400, "Tempel alamat profil (mis. https://instagram.com/akun) atau pilih platform + nama akun.")
    plat, user, url = a[0], normal_username(a[0], a[1]), a[2]
    opd_id = _opd_milik(s, aktor, badan.opd_id)
    n = s.query(AkunSosmed).filter(AkunSosmed.klien_id == aktor.klien.id).count()
    if n >= aktor.klien.kuota_akun:
        raise HTTPException(409, f"Kuota akun pantauan habis ({aktor.klien.kuota_akun}).")
    if s.query(AkunSosmed).filter_by(klien_id=aktor.klien.id, platform=plat).filter(
        AkunSosmed.username == user
    ).first():
        raise HTTPException(409, f"Akun {plat} {user} sudah dipantau.")
    from app.db import now_utc

    s.add(AkunSosmed(klien_id=aktor.klien.id, opd_id=opd_id, platform=plat, username=user, url=url,
                     aktif=True, asal="ditambah dari dasbor", dibuat_oleh=aktor.username, dibuat=now_utc()))
    audit_aman(s, aktor.username, "tambah_akun_sosmed", f"{plat}:{user}", None, opd_id, ip_klien(request))
    return _daftar_akun(s, aktor)


class UbahAkunIn(BaseModel):
    opd_id: int | None = None


@router.post("/akun/{aid}")
def ubah_akun(aid: int, badan: UbahAkunIn, request: Request, aktor: Aktor = Depends(aktor_saat_ini),
              s: OrmSession = Depends(get_db_session)):
    if not aktor.boleh_ubah("akun"):
        raise HTTPException(403, "Peran Anda tidak boleh mengubah akun pantauan.")
    a = s.query(AkunSosmed).filter_by(id=aid, klien_id=aktor.klien.id).first()
    if not a:
        raise HTTPException(404, "Akun tidak ditemukan.")
    a.opd_id = _opd_milik(s, aktor, badan.opd_id)
    audit_aman(s, aktor.username, "ubah_opd_akun", str(aid), None, a.opd_id, ip_klien(request))
    return _daftar_akun(s, aktor)


@router.delete("/akun/{aid}")
def hapus_akun(aid: int, request: Request, aktor: Aktor = Depends(aktor_saat_ini),
               s: OrmSession = Depends(get_db_session)):
    if not aktor.boleh_ubah("akun"):
        raise HTTPException(403, "Peran Anda tidak boleh mengubah akun pantauan.")
    a = s.query(AkunSosmed).filter_by(id=aid, klien_id=aktor.klien.id).first()
    if not a:
        raise HTTPException(404, "Akun tidak ditemukan.")
    s.delete(a)
    audit_aman(s, aktor.username, "hapus_akun_sosmed", f"{a.platform}:{a.username}", None, None, ip_klien(request))
    return _daftar_akun(s, aktor)


def _opd_milik(s: OrmSession, aktor: Aktor, opd_id: int | None) -> int | None:
    if opd_id in (None, "", 0):
        return None
    if not s.query(Opd).filter_by(id=opd_id, klien_id=aktor.klien.id).first():
        raise HTTPException(400, "OPD tidak ditemukan.")
    return opd_id


# ================================================================ OPD
@router.get("/opd")
def daftar_opd(aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    from app.services.social_monitor import rating_opd

    return rating_opd(s, aktor.klien.id)


class OpdIn(BaseModel):
    nama: str = Field(min_length=3, max_length=160)
    jenis: str = "Lainnya"
    situs: str = Field(default="", max_length=200)


@router.post("/opd")
def tambah_opd(badan: OpdIn, request: Request, aktor: Aktor = Depends(aktor_saat_ini),
               s: OrmSession = Depends(get_db_session)):
    if not aktor.boleh_ubah("opd"):
        raise HTTPException(403, "Peran Anda tidak boleh mengubah OPD.")
    nama = re.sub(r"\s+", " ", badan.nama).strip()
    if badan.jenis not in JENIS_OPD:
        raise HTTPException(400, "Jenis OPD tidak dikenal.")
    situs = badan.situs.strip()
    if situs and not url_aman(situs):
        raise HTTPException(400, "Situs harus alamat http(s).")
    ada = s.query(Opd).filter_by(klien_id=aktor.klien.id, nama=nama).first()
    if ada and ada.aktif:
        raise HTTPException(409, f'OPD "{nama}" sudah ada.')
    if ada:
        ada.aktif, ada.jenis, ada.situs = True, badan.jenis, situs
    else:
        from app.db import now_utc

        s.add(Opd(klien_id=aktor.klien.id, nama=nama, jenis=badan.jenis, situs=situs, aktif=True,
                  sumber="ditambah dari dasbor", dibuat=now_utc()))
    audit_aman(s, aktor.username, "tambah_opd", nama, None, badan.jenis, ip_klien(request))
    from app.services.social_monitor import rating_opd

    return rating_opd(s, aktor.klien.id)


@router.delete("/opd/{oid}")
def hapus_opd(oid: int, request: Request, aktor: Aktor = Depends(aktor_saat_ini),
              s: OrmSession = Depends(get_db_session)):
    if not aktor.boleh_ubah("opd"):
        raise HTTPException(403, "Peran Anda tidak boleh mengubah OPD.")
    o = s.query(Opd).filter_by(id=oid, klien_id=aktor.klien.id).first()
    if not o:
        raise HTTPException(404, "OPD tidak ditemukan.")
    o.aktif = False  # nonaktif — riwayat & akun tetap tersimpan
    audit_aman(s, aktor.username, "nonaktif_opd", o.nama, None, None, ip_klien(request))
    from app.services.social_monitor import rating_opd

    return rating_opd(s, aktor.klien.id)


# ================================================================ templat lembar pengumpul
@router.get("/lembar/templat")
def unduh_templat_lembar(aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    """XLSX templat kontrak pengumpul sosmed (lembar pengumpul) — terisi daftar akun yang dipantau."""
    from fastapi import Response

    from app.services.sheet_template import templat

    baris = [
        [a.platform, a.username, a.url, (a.opd.nama if a.opd_id and a.opd else ""),
         ("pemkab" if (a.opd_id and a.opd and a.opd.jenis == "Pemkab") else "resmi_opd") if a.opd_id else "",
         "ya", a.asal or ""]
        for a in s.query(AkunSosmed).filter_by(klien_id=aktor.klien.id, aktif=True)
        .filter(AkunSosmed.platform.in_(("instagram", "facebook", "tiktok")))
        .order_by(AkunSosmed.platform, AkunSosmed.username).all()
    ]
    data = templat(baris)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="sigap-templat-lembar-sosmed.xlsx"'},
    )


# ================================================================ kanal notifikasi
@router.get("/notifikasi")
def kanal(aktor: Aktor = Depends(aktor_saat_ini), s: OrmSession = Depends(get_db_session)):
    from app.config import get_settings

    st = get_settings()
    k = aktor.klien
    return {
        "email": k.notif_email, "telegram": k.notif_telegram, "wa": k.notif_wa,
        "koran_telegram": k.koran_telegram,
        "kanal_aktif": {
            "email": bool(st.smtp_host),
            "telegram": bool(st.telegram_token),
            "wa": bool(st.wa_webhook),
        },
    }


class KanalIn(BaseModel):
    email: str = Field(default="", max_length=400)
    telegram: str = Field(default="", max_length=200)
    wa: str = Field(default="", max_length=200)
    koran_telegram: str = Field(default="", max_length=200)


@router.post("/notifikasi")
def simpan_kanal(badan: KanalIn, request: Request, aktor: Aktor = Depends(aktor_saat_ini),
                 s: OrmSession = Depends(get_db_session)):
    if not aktor.boleh_ubah("notifikasi"):
        raise HTTPException(403, "Peran Anda tidak boleh mengubah kanal notifikasi.")
    nilai = {}
    for medan, pola in POLA_KANAL.items():
        daftar = [x.strip() for x in getattr(badan, medan).replace(";", ",").split(",") if x.strip()]
        if len(daftar) > 10:
            raise HTTPException(400, "Maksimal 10 tujuan per kanal.")
        for x in daftar:
            if not re.fullmatch(pola, x):
                raise HTTPException(400, f"Tujuan {medan} tidak sah: {x}")
        nilai[medan] = ", ".join(daftar)
    k = aktor.klien
    k.notif_email, k.notif_telegram, k.notif_wa, k.koran_telegram = (
        nilai["email"], nilai["telegram"], nilai["wa"], nilai["koran_telegram"]
    )
    audit_aman(s, aktor.username, "ubah_kanal_notifikasi", k.kode, None,
               f"email {len(nilai['email'])}, telegram {len(nilai['telegram'])}, wa {len(nilai['wa'])}",
               ip_klien(request))
    return kanal(aktor=aktor, s=s)
