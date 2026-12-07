"""Autentikasi & pengelolaan pengguna."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as OrmSession

from app.config import get_settings
from app.core import totp
from app.core.audit import audit_aman, catat_audit
from app.core.deps import (
    PERAN,
    Aktor,
    aktor_saat_ini,
    buat_sesi,
    butuh_peran,
    get_db_session,
    hapus_sesi,
    host_konsol,
    ip_klien,
    kuki_sesi_header,
)
from app.core.rate_limit import limiter_login
from app.core.security import cek_sandi, hash_palsu, hash_sandi, sandi_layak
from app.db import iso_wib, now_utc
from app.models import Pengguna, Sesi

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

MAKS_GAGAL = 5
MENIT_KUNCI = 15


class MasukIn(BaseModel):
    username: str = Field(max_length=32)
    password: str = Field(max_length=128)
    kode_totp: str | None = Field(default=None, max_length=32)


class GantiSandiIn(BaseModel):
    sandi_lama: str = Field(max_length=128)
    sandi_baru: str = Field(max_length=128)


class TotpAktifkanIn(BaseModel):
    rahasia: str = Field(min_length=16, max_length=64)
    kode: str = Field(min_length=6, max_length=8)


class TotpNonaktifIn(BaseModel):
    kode: str = Field(min_length=6, max_length=32)


class PenggunaIn(BaseModel):
    aksi: str
    id: int | None = None
    nama_pengguna: str | None = Field(default=None, max_length=32)
    nama_tampil: str | None = Field(default=None, max_length=60)
    peran: str | None = None
    sandi: str | None = Field(default=None, max_length=128)
    aktif: bool | None = None


@router.post("/masuk")
def masuk(badan: MasukIn, request: Request, response: Response, s: OrmSession = Depends(get_db_session)):
    ip = ip_klien(request)
    if not limiter_login.boleh(f"login:{ip}"):
        raise HTTPException(429, "Terlalu banyak percobaan dari alamat ini. Coba lagi 15 menit lagi.")
    st = get_settings()
    nama = badan.username.strip().lower()
    p = s.query(Pengguna).filter(Pengguna.nama_pengguna == nama).first()
    now = now_utc()
    if p and p.kunci_sampai and p.kunci_sampai > now:
        cek_sandi(badan.password, hash_palsu())
        catat_audit(s, nama, "masuk_ditolak", "akun terkunci", None, None, ip)
        s.commit()
        raise HTTPException(429, "Akun terkunci sementara karena terlalu banyak percobaan. Coba lagi nanti.")
    sah = cek_sandi(badan.password, p.sandi_hash if p else hash_palsu()) and bool(p) and bool(p.aktif)
    if not sah:
        if p:
            p.gagal = (p.gagal or 0) + 1
            if p.gagal >= MAKS_GAGAL:
                p.kunci_sampai = now + timedelta(minutes=MENIT_KUNCI)
                p.gagal = 0
        catat_audit(s, (nama or "-")[:60], "masuk_gagal", "pengguna", None, None, ip)
        s.commit()
        raise HTTPException(401, "Nama pengguna atau kata sandi salah.")
    # Pemisahan domain konsol: hanya peran 'pemilik' yang boleh masuk lewat domain konsol (agent.wonten.tech)
    if st.console_hosts and host_konsol(request) and p.peran != "pemilik":
        catat_audit(s, nama, "masuk_ditolak", "bukan pemilik konsol", None, None, ip)
        s.commit()
        raise HTTPException(403, "Akun klien tidak dapat masuk ke Konsol Pengelola.")
    # ---- MFA: bila aktif, kode TOTP (atau kode pemulihan) wajib
    if p.totp_rahasia:
        kode = (badan.kode_totp or "").strip()
        if not kode:
            catat_audit(s, nama, "masuk_gagal", "totp kosong", None, None, ip)
            s.commit()
            raise HTTPException(401, "Kode TOTP wajib diisi.")
        if totp.verifikasi_kode(p.totp_rahasia, kode):
            pass  # kode authenticator sah
        elif totp.cocok_pemulihan(kode, p.totp_pulih_hash):
            # kode pemulihan dipakai sekali → MFA dimatikan agar pengguna daftar ulang
            p.totp_rahasia = None
            p.totp_pulih_hash = None
            catat_audit(s, nama, "mfa_pemulihan", "pengguna", "aktif", "nonaktif (kode pemulihan dipakai)", ip)
        else:
            p.gagal = (p.gagal or 0) + 1
            if p.gagal >= MAKS_GAGAL:
                p.kunci_sampai = now + timedelta(minutes=MENIT_KUNCI)
                p.gagal = 0
            catat_audit(s, nama, "masuk_gagal", "totp salah", None, None, ip)
            s.commit()
            raise HTTPException(401, "Kode TOTP salah.")
    p.gagal = 0
    p.kunci_sampai = None
    p.terakhir_masuk = now
    token = buat_sesi(s, p.id, ip, request.headers.get("user-agent", ""), st.session_hours)
    catat_audit(s, p.nama_pengguna, "masuk", "sesi", None, p.peran, ip)
    s.commit()
    kuki_sesi_header(response, token, st.session_hours, st.cookie_secure)
    return {"nama": p.nama_tampil or p.nama_pengguna, "peran": p.peran, "pengguna": p.nama_pengguna,
            "mfa": bool(p.totp_rahasia)}


# ---------------------------------------------------------------- MFA TOTP (opt-in)
@router.get("/totp")
def totp_status(aktor: Aktor = Depends(aktor_saat_ini)):
    return {"aktif": bool(aktor.pengguna.totp_rahasia)}


@router.post("/totp/mulai")
def totp_mulai(aktor: Aktor = Depends(aktor_saat_ini)):
    """Terbitkan rahasia sementara + QR. Belum aktif sampai /totp/aktifkan berhasil."""
    if aktor.pengguna.totp_rahasia:
        raise HTTPException(409, "MFA sudah aktif. Matikan dahulu bila ingin daftar ulang.")
    rahasia = totp.rahasia_baru()
    uri = totp.uri_otpauth(rahasia, aktor.username)
    return {"rahasia": rahasia, "otpauth_uri": uri, "qr_data_uri": totp.qr_data_uri(uri)}


@router.post("/totp/aktifkan")
def totp_aktifkan(badan: TotpAktifkanIn, request: Request, aktor: Aktor = Depends(aktor_saat_ini),
                  s: OrmSession = Depends(get_db_session)):
    if aktor.pengguna.totp_rahasia:
        raise HTTPException(409, "MFA sudah aktif.")
    if not limiter_login.boleh(f"totp:{ip_klien(request)}"):
        raise HTTPException(429, "Terlalu banyak percobaan. Coba lagi nanti.")
    if not totp.verifikasi_kode(badan.rahasia, badan.kode):
        raise HTTPException(400, "Kode tidak cocok dengan rahasia baru — pastikan jam perangkat benar dan coba lagi.")
    p = s.get(Pengguna, aktor.pengguna.id)
    p.totp_rahasia = badan.rahasia
    kode_pulih, pulih_hash = totp.kode_pemulihan_baru()
    p.totp_pulih_hash = pulih_hash
    catat_audit(s, aktor.username, "mfa_aktifkan", p.nama_pengguna, None, "TOTP aktif", ip_klien(request))
    s.commit()
    return {"pesan": "MFA aktif. Simpan kode pemulihan ini — hanya ditampilkan sekali.",
            "kode_pemulihan": kode_pulih}


@router.post("/totp/nonaktifkan")
def totp_nonaktifkan(badan: TotpNonaktifIn, request: Request, aktor: Aktor = Depends(aktor_saat_ini),
                     s: OrmSession = Depends(get_db_session)):
    p = s.get(Pengguna, aktor.pengguna.id)
    if not p.totp_rahasia:
        raise HTTPException(409, "MFA memang belum aktif.")
    if not limiter_login.boleh(f"totp:{ip_klien(request)}"):
        raise HTTPException(429, "Terlalu banyak percobaan. Coba lagi nanti.")
    if not totp.verifikasi_kode(p.totp_rahasia, badan.kode):
        catat_audit(s, aktor.username, "mfa_nonaktif_gagal", p.nama_pengguna, None, None, ip_klien(request))
        s.commit()
        raise HTTPException(401, "Kode TOTP salah.")
    p.totp_rahasia = None
    p.totp_pulih_hash = None
    catat_audit(s, aktor.username, "mfa_nonaktifkan", p.nama_pengguna, "aktif", "nonaktif", ip_klien(request))
    s.commit()
    return {"pesan": "MFA dimatikan."}


@router.post("/keluar")
def keluar(request: Request, response: Response, s: OrmSession = Depends(get_db_session)):
    from app.core.security import sidik

    token = request.cookies.get("sigap_sesi", "")
    p = (
        s.query(Pengguna)
        .join(Sesi, Sesi.pengguna_id == Pengguna.id)
        .filter(Sesi.token_hash == sidik(token))
        .first()
        if token
        else None
    )
    if p:
        catat_audit(s, p.nama_pengguna, "keluar", "sesi", None, None, ip_klien(request))
    hapus_sesi(s, token)
    s.commit()
    st = get_settings()
    response.set_cookie("sigap_sesi", "", max_age=0, httponly=True, samesite="strict",
                        secure=st.cookie_secure, path="/")
    return {"ok": True}


@router.get("/saya")
def saya(aktor: Aktor = Depends(aktor_saat_ini)):
    return {"nama": aktor.nama, "pengguna": aktor.username, "peran": aktor.peran, "klien": aktor.klien.nama}


@router.post("/sandi")
def ganti_sandi(badan: GantiSandiIn, request: Request, aktor: Aktor = Depends(aktor_saat_ini),
                s: OrmSession = Depends(get_db_session)):
    if not limiter_login.boleh(f"sandi:{ip_klien(request)}"):
        raise HTTPException(429, "Terlalu banyak percobaan. Coba lagi 15 menit lagi.")
    p = s.get(Pengguna, aktor.pengguna.id)
    if not cek_sandi(badan.sandi_lama, p.sandi_hash):
        raise HTTPException(400, "Sandi lama salah.")
    galat = sandi_layak(badan.sandi_baru)
    if galat:
        raise HTTPException(400, galat[0].upper() + galat[1:] + ".")
    if badan.sandi_baru == badan.sandi_lama:
        raise HTTPException(400, "Sandi baru harus berbeda dari sandi lama.")
    p.sandi_hash = hash_sandi(badan.sandi_baru)
    # akhiri sesi lain (sesi ini dipertahankan)
    from app.core.security import sidik

    token = request.cookies.get("sigap_sesi", "")
    s.query(Sesi).filter(Sesi.pengguna_id == p.id, Sesi.token_hash != sidik(token)).delete()
    audit_aman(s, p.nama_pengguna, "ganti_sandi", p.nama_pengguna, None, None, ip_klien(request))
    return {"pesan": "Sandi diganti. Sesi di perangkat lain diakhiri."}


# ------------------------------------------------------------ pengelolaan pengguna (admin)
def _daftar_pengguna(s: OrmSession, aktor: Aktor) -> list[dict]:
    now = now_utc().isoformat()
    q = s.query(Pengguna)
    if aktor.peran != "pemilik":
        q = q.filter(Pengguna.klien_id == aktor.klien.id, Pengguna.peran != "pemilik")
    return [
        {
            "id": p.id, "klien_id": p.klien_id, "nama_pengguna": p.nama_pengguna, "nama_tampil": p.nama_tampil,
            "peran": p.peran, "aktif": bool(p.aktif), "dibuat": iso_wib(p.dibuat),
            "terakhir_masuk": iso_wib(p.terakhir_masuk),
            "terkunci_sampai": iso_wib(p.kunci_sampai) if p.kunci_sampai and p.kunci_sampai.isoformat() > now else None,
        }
        for p in q.order_by(Pengguna.aktif.desc(), Pengguna.peran, Pengguna.nama_pengguna).all()
    ]


@router.get("/pengguna")
def daftar(aktor: Aktor = Depends(butuh_peran("admin")), s: OrmSession = Depends(get_db_session)):
    peran_boleh = [r for r in PERAN if aktor.peran == "pemilik" or r != "pemilik"]
    return {"pengguna": _daftar_pengguna(s, aktor), "peran": peran_boleh, "saya": aktor.pengguna.id}


@router.post("/pengguna")
def kelola(badan: PenggunaIn, request: Request, aktor: Aktor = Depends(butuh_peran("admin")),
           s: OrmSession = Depends(get_db_session)):
    import re

    ip = ip_klien(request)
    peran_boleh = {r for r in PERAN if aktor.peran == "pemilik" or r != "pemilik"}
    if badan.aksi == "tambah":
        nama = (badan.nama_pengguna or "").strip().lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,31}", nama):
            raise HTTPException(400, "Nama pengguna 3-32 karakter: huruf kecil, angka, titik, garis bawah, atau tanda hubung.")
        if badan.peran not in peran_boleh:
            raise HTTPException(400, "Peran tidak dikenal atau tidak diizinkan.")
        galat = sandi_layak(badan.sandi or "")
        if galat:
            raise HTTPException(400, "Kata sandi awal: " + galat + ".")
        if s.query(Pengguna).filter(Pengguna.nama_pengguna == nama).first():
            raise HTTPException(409, f"Nama pengguna {nama} sudah dipakai.")
        s.add(Pengguna(klien_id=aktor.klien.id, nama_pengguna=nama,
                       nama_tampil=(badan.nama_tampil or nama)[:60], peran=badan.peran,
                       sandi_hash=hash_sandi(badan.sandi), aktif=True, dibuat=now_utc()))
        audit_aman(s, aktor.username, "tambah_pengguna", nama, None, badan.peran, ip)
        return {"pengguna": _daftar_pengguna(s, aktor), "pesan": f"Pengguna {nama} ditambahkan."}

    if badan.id is None:
        raise HTTPException(400, "id pengguna tidak sah")
    t = s.get(Pengguna, badan.id)
    if not t or (aktor.peran != "pemilik" and (t.klien_id != aktor.klien.id or t.peran == "pemilik")):
        raise HTTPException(404, "Pengguna tidak ditemukan.")
    diri = t.id == aktor.pengguna.id

    if badan.aksi == "ubah":
        peran = badan.peran or t.peran
        tampil = badan.nama_tampil if badan.nama_tampil is not None else (t.nama_tampil or "")
        aktif = badan.aktif if badan.aktif is not None else bool(t.aktif)
        if peran not in peran_boleh:
            raise HTTPException(400, "Peran tidak dikenal atau tidak diizinkan.")
        if diri and (peran != t.peran or not aktif):
            raise HTTPException(400, "Anda tidak bisa mengubah peran atau menonaktifkan akun Anda sendiri.")
        if t.peran == "admin" and t.aktif and (peran != "admin" or not aktif):
            lain = s.query(Pengguna).filter(
                Pengguna.klien_id == t.klien_id, Pengguna.peran == "admin",
                Pengguna.aktif.is_(True), Pengguna.id != t.id,
            ).count()
            if not lain:
                raise HTTPException(400, "Harus ada minimal satu admin aktif.")
        lama = f"{t.peran}/{'aktif' if t.aktif else 'nonaktif'}"
        t.peran, t.nama_tampil, t.aktif = peran, (tampil or t.nama_pengguna)[:60], aktif
        if not aktif or peran != t.peran:
            s.query(Sesi).filter(Sesi.pengguna_id == t.id).delete()
        audit_aman(s, aktor.username, "ubah_pengguna", t.nama_pengguna, lama,
                   f"{peran}/{'aktif' if aktif else 'nonaktif'}", ip)
        return {"pengguna": _daftar_pengguna(s, aktor), "pesan": f"Pengguna {t.nama_pengguna} diperbarui."}

    if badan.aksi == "sandi":
        galat = sandi_layak(badan.sandi or "")
        if galat:
            raise HTTPException(400, galat[0].upper() + galat[1:] + ".")
        t.sandi_hash = hash_sandi(badan.sandi)
        t.gagal, t.kunci_sampai = 0, None
        if not diri:
            s.query(Sesi).filter(Sesi.pengguna_id == t.id).delete()
        audit_aman(s, aktor.username, "atur_ulang_sandi", t.nama_pengguna, None, None, ip)
        return {"pengguna": _daftar_pengguna(s, aktor), "pesan": f"Sandi {t.nama_pengguna} diatur ulang; sesinya diakhiri."}

    raise HTTPException(400, "aksi tidak dikenal")
