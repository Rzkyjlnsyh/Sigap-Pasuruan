"""Dependensi FastAPI: sesi, RBAC, tenant, IP klien, rate-limit."""
from __future__ import annotations

import secrets
from collections.abc import Callable
from dataclasses import dataclass, field

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from app.core.security import origin_sah, sidik
from app.db import now_utc
from app.models import Klien, Pengguna, Sesi

PERAN = ("pemilik", "admin", "analis", "operator", "pimpinan", "opd")
# Hak ubah per sumber daya (baca = semua peran ter-login) — port dari HAK_UBAH repo lama.
HAK_UBAH: dict[str, tuple[str, ...]] = {
    "kata-kunci": ("pemilik", "admin"),
    "akun": ("pemilik", "admin"),
    "opd": ("pemilik", "admin"),
    "notifikasi": ("pemilik", "admin"),
    "pengguna": ("pemilik", "admin"),
    "isu": ("pemilik", "admin", "analis"),
    "koreksi": ("pemilik", "admin", "analis"),
    "kategori": ("pemilik", "admin"),
    "sumber": ("pemilik", "admin"),
    "pengaturan": ("pemilik", "admin"),
    "job": ("pemilik", "admin"),
    "peringatan": ("pemilik", "admin", "analis", "operator", "pimpinan", "opd"),
}
CSRF_HEADER = "x-sigap-csrf"


@dataclass
class Aktor:
    """Identitas peminta: pengguna dasbor (dan kliennya)."""

    pengguna: Pengguna
    klien: Klien
    peran: str = field(init=False)

    def __post_init__(self) -> None:
        self.peran = self.pengguna.peran

    @property
    def nama(self) -> str:
        return self.pengguna.nama_tampil or self.pengguna.nama_pengguna

    @property
    def username(self) -> str:
        return self.pengguna.nama_pengguna

    def boleh_ubah(self, sumber_dayu: str) -> bool:
        return self.peran in HAK_UBAH.get(sumber_dayu, ("admin",))


def get_db_session(request: Request) -> OrmSession:
    """Satu sesi ORM per permintaan (commit otomatis bila tidak ada galat)."""
    s: OrmSession = request.app.state.db_session_factory()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def ip_klien(request: Request) -> str:
    """IP klien dari reverse-proxy tepercaya (nginx selalu menyetel X-Real-IP).

    X-Forwarded-For sengaja TIDAK dipakai: elemen pertamanya bisa dipalsukan klien.
    """
    return (request.headers.get("x-real-ip") or request.client.host if request.client else "").strip()[:45]


def _kuki_sesi(request: Request) -> str:
    return request.cookies.get("sigap_sesi", "")


def ambil_sesi(s: OrmSession, token: str) -> Pengguna | None:
    if not token:
        return None
    row = s.execute(
        select(Pengguna)
        .join(Sesi, Sesi.pengguna_id == Pengguna.id)
        .where(Sesi.token_hash == sidik(token), Sesi.kedaluwarsa >= now_utc(), Pengguna.aktif.is_(True))
    ).scalar_one_or_none()
    return row


def aktor_saat_ini(request: Request, s: OrmSession = Depends(get_db_session)) -> Aktor:
    """Wajib login + (untuk mutasi) header CSRF dan Origin yang sah."""
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get(CSRF_HEADER) != "1":
            raise HTTPException(403, "Permintaan tulis wajib menyertakan header X-Sigap-CSRF.")
        if not origin_sah(request.headers.get("origin"), request.headers.get("host")):
            raise HTTPException(403, "Asal permintaan tidak sah.")
    p = ambil_sesi(s, _kuki_sesi(request))
    if p is None:
        raise HTTPException(401, "Belum masuk atau sesi berakhir.")
    klien = s.get(Klien, p.klien_id)
    if klien is None or not klien.aktif:
        raise HTTPException(403, "Tenant tidak aktif.")
    return Aktor(pengguna=p, klien=klien)


def host_konsol(request: Request) -> bool:
    """True bila permintaan datang melalui domain Konsol Pemilik (SIGAP_CONSOLE_HOSTS)."""
    from app.config import get_settings

    st = get_settings()
    if not st.console_hosts:
        return True
    host = (request.headers.get("host") or "").split(":")[0].lower()
    return host in {h.lower() for h in st.console_hosts}


def butuh_peran(*peran: str) -> Callable[[Aktor], Aktor]:
    def _cek(aktor: Aktor = Depends(aktor_saat_ini)) -> Aktor:
        if aktor.peran == "pemilik":
            return aktor
        if aktor.peran not in peran:
            raise HTTPException(403, f"Peran Anda ({aktor.peran}) tidak boleh melakukan aksi ini.")
        return aktor

    return _cek


def butuh_pemilik(request: Request, aktor: Aktor = Depends(aktor_saat_ini)) -> Aktor:
    """Khusus pemilik mesin (dan wajib lewat host konsol bila SIGAP_CONSOLE_HOSTS disetel)."""
    if aktor.peran != "pemilik":
        raise HTTPException(403, "Khusus pengelola mesin (pemilik).")
    if not host_konsol(request):
        raise HTTPException(403, "Endpoint konsol hanya dapat diakses melalui domain konsol pengelola.")
    return aktor


def butuh_mesin(request: Request, aktor: Aktor = Depends(aktor_saat_ini)) -> Aktor:
    """Pengaturan mesin (AI, job, parameter, kategori): di produksi terpisah khusus pemilik via konsol."""
    from app.config import get_settings

    st = get_settings()
    if st.console_hosts:
        if aktor.peran != "pemilik" or not host_konsol(request):
            raise HTTPException(403, "Pengaturan mesin hanya tersedia di Konsol Pengelola.")
        return aktor
    if aktor.peran not in ("pemilik", "admin"):
        raise HTTPException(403, f"Peran Anda ({aktor.peran}) tidak boleh mengakses pengaturan mesin.")
    return aktor


def buat_sesi(s: OrmSession, pengguna_id: int, ip: str, ua: str, jam: int) -> str:
    """Terbitkan sesi baru; bersihkan sesi kedaluwarsa milik pengguna ini."""
    from datetime import timedelta

    now = now_utc()
    s.query(Sesi).where(Sesi.kedaluwarsa < now).delete()
    token = secrets.token_urlsafe(32)
    s.add(
        Sesi(
            token_hash=sidik(token),
            pengguna_id=pengguna_id,
            dibuat=now,
            kedaluwarsa=now + timedelta(hours=jam),
            ip=ip[:45],
            ua=(ua or "")[:200],
        )
    )
    return token


def kuki_sesi_header(response: Response, token: str, jam: int, secure: bool) -> None:
    response.set_cookie(
        "sigap_sesi",
        token,
        max_age=jam * 3600,
        httponly=True,
        samesite="strict",
        secure=secure,
        path="/",
    )


def hapus_sesi(s: OrmSession, token: str) -> None:
    if token:
        s.query(Sesi).where(Sesi.token_hash == sidik(token)).delete()
