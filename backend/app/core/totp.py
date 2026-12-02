"""MFA TOTP (RFC 6238) + kode pemulihan sekali-pakai — primitif & alur.

Alur:
  mulai  → generator rahasia sementara (belum disimpan) + URI otpauth + QR data-URI
  aktifkan → verifikasi kode terhadap rahasia tsb → simpan + terbitkan 1 kode pemulihan (sekali tampil)
  masuk  → sandi benar + (MFA aktif) wajib kode TOTP; kode pemulihan bisa dipakai sekali
           dan otomatis mematikan MFA (wajib daftar ulang — akun hilang-ponsel tetap bisa diselamatkan)
  nonaktifkan → verifikasi kode TOTP berjalan → rahasia dibuang
"""
from __future__ import annotations

import base64
import hashlib
import io
import secrets

import pyotp

PANJANG_PULIH = 16  # karakter alfanumerik


def rahasia_baru() -> str:
    return pyotp.random_base32()


def uri_otpauth(rahasia: str, nama_pengguna: str, penerbit: str = "SIGAP Pasuruan") -> str:
    return pyotp.totp.TOTP(rahasia).provisioning_uri(name=nama_pengguna, issuer_name=penerbit)


def qr_data_uri(uri: str) -> str:
    """QR PNG sebagai data-URI (dipindai aplikasi authenticator; tanpa berkas sementara)."""
    import qrcode

    img = qrcode.make(uri)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def verifikasi_kode(rahasia: str, kode: str) -> bool:
    """Kode 6 digit saat ini (toleransi ±30 detik)."""
    if not rahasia or not kode:
        return False
    kode = kode.strip().replace(" ", "")
    if not kode.isdigit() or len(kode) != 6:
        return False
    return pyotp.TOTP(rahasia).verify(kode, valid_window=1)


def kode_pemulihan_baru() -> tuple[str, str]:
    """(kode_tampil, sidik_sha256) — kode tampil SEKALI; hanya sidik yang disimpan."""
    kode = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(PANJANG_PULIH))
    return kode, hashlib.sha256(kode.encode()).hexdigest()


def cocok_pemulihan(kode: str, pulih_hash: str | None) -> bool:
    if not pulih_hash or not kode:
        return False
    return secrets.compare_digest(hashlib.sha256(kode.strip().upper().encode()).hexdigest(), pulih_hash)
