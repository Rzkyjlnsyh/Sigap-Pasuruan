"""Primitif keamanan: hash sandi, sesi, kunci API, validasi URL & CSRF.

  * Sandi: PBKDF2-SHA256 (600.000 iterasi, garam acak 16 byte) — format kompatibel
    dengan repo lama agar data bisa dipindahkan: pbkdf2_sha256$iter$garam$hash.
  * Sesi & kunci API: token acak URL-safe 256-bit; DB hanya menyimpan sidik SHA-256.
  * CSRF untuk SPA same-origin: permintaan tulis wajib membawa header X-Sigap-CSRF
    DAN header Origin (bila ada) harus sama host — dua lapis, tanpa state tambahan.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from urllib.parse import urlparse

PBKDF2_ITERASI = 600_000
API_KEY_PREFIX = "sgp_"
_UNSAFE_SCHEME = re.compile(r"^(javascript|data|file|vbscript|about):", re.I)


def hash_sandi(sandi: str) -> str:
    if not isinstance(sandi, str) or not sandi:
        raise ValueError("sandi kosong")
    garam = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", sandi.encode("utf-8"), garam, PBKDF2_ITERASI)
    return (
        f"pbkdf2_sha256${PBKDF2_ITERASI}$"
        f"{base64.b64encode(garam).decode()}${base64.b64encode(dk).decode()}"
    )


def cek_sandi(sandi: str, tersimpan: str | None) -> bool:
    try:
        algo, iterasi, garam_b64, hash_b64 = (tersimpan or "").split("$")
        if algo != "pbkdf2_sha256":
            return False
        uji = hashlib.pbkdf2_hmac(
            "sha256", sandi.encode("utf-8"), base64.b64decode(garam_b64), int(iterasi)
        )
        return hmac.compare_digest(uji, base64.b64decode(hash_b64))
    except (ValueError, TypeError):
        return False


# Hash palsu untuk pengguna tak dikenal — menjaga waktu jawab tetap sama (anti user-enumeration).
_HASH_PALSU = hash_sandi(secrets.token_hex(16))


def hash_palsu() -> str:
    return _HASH_PALSU


def sandi_layak(sandi: str) -> str | None:
    """Validasi kebijakan sandi; kembalikan pesan galat atau None bila layak."""
    if len(sandi) < 12:
        return "sandi minimal 12 karakter"
    if sandi.lower() == sandi or sandi.upper() == sandi or not any(c.isdigit() for c in sandi):
        return "sandi harus memuat huruf besar, huruf kecil, dan angka"
    return None


def sidik(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def token_baru() -> str:
    return secrets.token_urlsafe(32)


def api_key_baru() -> str:
    return API_KEY_PREFIX + secrets.token_urlsafe(32)


def api_key_sah_format(kunci: str) -> bool:
    return bool(kunci) and kunci.startswith(API_KEY_PREFIX) and len(kunci) == len(API_KEY_PREFIX) + 43


def url_aman(url: str | None) -> bool:
    """Hanya http(s) dengan host — menolak javascript:, data:, file:, dsb."""
    try:
        u = urlparse((url or "").strip())
    except ValueError:
        return False
    return u.scheme in ("http", "https") and bool(u.netloc) and not _UNSAFE_SCHEME.match(url or "")


def origin_sah(origin: str | None, host: str | None) -> bool:
    """Origin (bila dikirim peramban) harus sama-host dengan permintaan."""
    if not origin:
        return True
    return urlparse(origin).netloc == (host or "")
