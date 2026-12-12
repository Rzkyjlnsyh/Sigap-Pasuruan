"""Helper jejak audit + keamanan tingkat HTTP (middleware)."""
from __future__ import annotations

import hashlib
import ipaddress
import socket

from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response

from app.core.deps import ip_klien
from app.core.rate_limit import limiter_api
from app.db import iso_wib, now_utc
from app.models import AuditLog

# Header keamanan — diterapkan pada SEMUA respons (termasuk galat).
HEADER_AMAN = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    ),
}


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        resp = await call_next(request)
        for k, v in HEADER_AMAN.items():
            resp.headers.setdefault(k, v)
        if request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https":
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return resp


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Batas laju global per-IP untuk seluruh /api (lapis app; lapis pertama ada di nginx)."""

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path.startswith("/api/"):
            if not limiter_api.boleh(f"ip:{ip_klien(request)}"):
                return JSONResponse({"galat": "Terlalu banyak permintaan. Coba lagi beberapa saat."}, status_code=429)
        return await call_next(request)


class TrustedHostMiddleware(BaseHTTPMiddleware):
    """Validasi Host header (mitigasi BadHost-class CVE; nginx juga memvalidasi).

    `hosts` kosong berarti menerima semua (dev). Di produksi setel SIGAP_HOSTS=koma,terpisah.
    """

    def __init__(self, app, hosts: list[str] | None = None) -> None:
        super().__init__(app)
        self.hosts = {h.lower() for h in hosts} if hosts else None

    async def dispatch(self, request: Request, call_next) -> Response:
        if self.hosts:
            host = (request.headers.get("host") or "").split(":")[0].lower()
            if host not in self.hosts:
                return JSONResponse({"galat": "Host tidak dikenal."}, status_code=400)
        return await call_next(request)


# ---------------------------------------------------------------------- audit
def _hash_rantai(hash_sebelumnya: str | None, waktu: str, aktor: str, aksi: str, entitas: str,
                 lama: str | None, baru: str | None, ip: str) -> str:
    """SHA-256 berantai: mengubah/membuang baris lama memutus rantai."""
    payload = "|".join((hash_sebelumnya or "genesis", waktu, aktor, aksi, entitas, lama or "-", baru or "-", ip))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def catat_audit(s, aktor: str, aksi: str, entitas: str, lama=None, baru=None, ip: str = "") -> None:
    """Tulis satu baris audit berantai (tidak pernah melempar — audit tidak boleh membatalkan operasi)."""
    try:
        waktu = now_utc()
        waktu_iso = waktu.isoformat(timespec="seconds")
        terakhir = s.query(AuditLog).order_by(AuditLog.id.desc()).first()
        hash_sebelumnya = terakhir.hash_baru if terakhir else None
        baru_str = None if baru is None else str(baru)[:300]
        lama_str = None if lama is None else str(lama)[:300]
        s.add(
            AuditLog(
                waktu=waktu,
                aktor=(aktor or "-")[:64],
                aksi=aksi[:32],
                entitas=str(entitas or "")[:160],
                nilai_lama=lama_str,
                nilai_baru=baru_str,
                ip=(ip or "")[:45],
                hash_sebelumnya=hash_sebelumnya,
                hash_baru=_hash_rantai(hash_sebelumnya, waktu_iso, (aktor or "-")[:64], aksi[:32],
                                       str(entitas or "")[:160], lama_str, baru_str, (ip or "")[:45]),
            )
        )
    except Exception:  # pragma: no cover
        pass


def verifikasi_audit(s) -> dict:
    """Periksa integritas rantai dari awal. Kembalikan (total, rusak_mulai_id, sah)."""
    total = 0
    hash_sebelumnya: str | None = None
    rusak_mulai: int | None = None
    for r in s.query(AuditLog).order_by(AuditLog.id).all():
        total += 1
        dugaan = _hash_rantai(
            hash_sebelumnya, r.waktu.isoformat(timespec="seconds"), r.aktor, r.aksi,
            r.entitas, r.nilai_lama, r.nilai_baru, r.ip,
        )
        if r.hash_baru is None or r.hash_baru != dugaan:
            rusak_mulai = r.id
            break
        hash_sebelumnya = r.hash_baru
    return {"total": total, "rusak_mulai_id": rusak_mulai, "sah": rusak_mulai is None}


def audit_aman(s, aktor: str, aksi: str, entitas: str, lama=None, baru=None, ip: str = "") -> None:
    """catat_audit + commit; dipakai setelah operasi tulis selesai."""
    catat_audit(s, aktor, aksi, entitas, lama, baru, ip)
    try:
        s.commit()
    except Exception:  # pragma: no cover
        s.rollback()


# ---------------------------------------------------------------------- SSRF guard
_JARINGAN_BLOKIR: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
for _cidr in (
    "127.0.0.0/8", "::1/128",                       # loopback
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fd00::/8", "fe80::/10",  # privat & link-local
    "169.254.0.0/16",                                 # link-local (termasuk metadata cloud 169.254.169.254)
    "0.0.0.0/8", "100.64.0.0/10", "198.18.0.0/15",   # unusable / CGNAT / benchmark
    "fc00::/7",
):
    _JARINGAN_BLOKIR.append(ipaddress.ip_network(_cidr))


def cek_host_eksternal(url_host: str) -> None:
    """Tolak alamat yang resolve ke jaringan internal (guard SSRF untuk crawler).

    Dipanggil sebelum httpx menarik URL dari tabel sumber/konfigurasi.
    """
    host = (url_host or "").strip().strip("[]").lower()
    if not host or host in ("localhost", "localhost.localdomain"):
        raise HTTPException(400, f"Alamat internal tidak boleh ditarik: {url_host}")
    try:
        ip_lit = ipaddress.ip_address(host)
        if any(ip_lit in net for net in _JARINGAN_BLOKIR):
            raise HTTPException(400, f"Alamat internal tidak boleh ditarik: {url_host}")
        return
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as e:
        raise HTTPException(400, f"Host tidak bisa diselesaikan: {url_host}") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if any(ip in net for net in _JARINGAN_BLOKIR):
            raise HTTPException(400, f"Alamat internal tidak boleh ditarik: {url_host}")


def cek_url_eksternal(url: str) -> None:
    """Validasi URL lengkap bebas SSRF (loopback, LAN privat, metadata cloud)."""
    from urllib.parse import urlparse

    host = urlparse(url).hostname
    if not host:
        raise HTTPException(400, "URL tidak memiliki host yang sah.")
    cek_host_eksternal(host)


__all__ = [
    "HEADER_AMAN",
    "RateLimitMiddleware",
    "SecurityHeadersMiddleware",
    "TrustedHostMiddleware",
    "audit_aman",
    "catat_audit",
    "cek_host_eksternal",
    "cek_url_eksternal",
    "iso_wib",
]
