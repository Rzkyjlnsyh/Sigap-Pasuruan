"""Enkripsi rahasia at-rest tanpa dependensi tambahan.

Kunci layanan (API key) tidak boleh tersimpan polos di basis data. Modul ini
memakai konstruksi sederhana yang aman untuk tujuan ini:

  kunci_stream = HMAC-SHA256(secret_key, nonce || counter)
  ciphertext   = plaintext XOR kunci_stream
  tag          = HMAC-SHA256(secret_key, nonce || ciphertext)

Format tersimpan: ``v1:<nonce_hex>:<ciphertext_hex>:<tag_hex>``.

Catatan keamanan: ini **bukan** AEAD baku seperti AES-GCM/Fernet. Dipilih karena
`cryptography` tidak tersedia di lingkungan ini dan menambah dependensi biner
tidak diinginkan. Untuk kebutuhan lebih kuat, ganti isi `enkripsi`/`dekripsi`
dengan Fernet — API modul ini tidak perlu berubah.
"""
from __future__ import annotations

import hashlib
import hmac
import os

from app.config import get_settings

VERSI = "v1"


def _kunci() -> bytes:
    """Turunan kunci dari SECRET_KEY aplikasi."""
    rahasia = get_settings().secret_key or "sigap-kunci-pengembangan-lokal"
    return hashlib.sha256(b"sigap-rahasia-v1|" + rahasia.encode("utf-8")).digest()


def _stream(nonce: bytes, panjang: int) -> bytes:
    k = _kunci()
    keluaran = bytearray()
    blok = 0
    while len(keluaran) < panjang:
        keluaran += hmac.new(k, nonce + blok.to_bytes(4, "big"), hashlib.sha256).digest()
        blok += 1
    return bytes(keluaran[:panjang])


def _tag(nonce: bytes, sandi: bytes) -> bytes:
    return hmac.new(_kunci(), nonce + sandi, hashlib.sha256).digest()


def enkripsi(teks: str) -> str:
    """Teks biasa → string tersimpan. Mengembalikan "" untuk input kosong."""
    if not teks:
        return ""
    data = teks.encode("utf-8")
    nonce = os.urandom(16)
    sandi = bytes(a ^ b for a, b in zip(data, _stream(nonce, len(data)), strict=True))
    return f"{VERSI}:{nonce.hex()}:{sandi.hex()}:{_tag(nonce, sandi).hex()}"


def dekripsi(simpan: str) -> str:
    """Kebalikan `enkripsi`. Mengembalikan "" bila format rusak atau tag tidak cocok."""
    if not simpan:
        return ""
    try:
        versi, nonce_hex, sandi_hex, tag_hex = simpan.split(":")
        if versi != VERSI:
            return ""
        nonce, sandi, tag = bytes.fromhex(nonce_hex), bytes.fromhex(sandi_hex), bytes.fromhex(tag_hex)
    except (ValueError, AttributeError):
        return ""
    if not hmac.compare_digest(tag, _tag(nonce, sandi)):
        return ""
    return bytes(a ^ b for a, b in zip(sandi, _stream(nonce, len(sandi)), strict=True)).decode("utf-8", "replace")


def samarkan(teks: str) -> str:
    """Tampilan aman untuk UI: hanya 4 karakter terakhir."""
    if not teks:
        return ""
    return "••••" + teks[-4:] if len(teks) > 8 else "••••"
