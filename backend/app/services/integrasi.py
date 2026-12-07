"""Penyimpanan terenkripsi (AES-256-GCM) untuk konfigurasi integrasi eksternal (Meta Graph API).

Seluruh kunci dikelola dari Konsol Pemilik (agent.wonten.tech), tidak pernah hardcoded
dan tidak pernah dikirim polos kembali ke frontend (hanya tampil tersamar).
"""
from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy.orm import Session as OrmSession

from app.core.rahasia import dekripsi, enkripsi, samarkan
from app.db import now_utc
from app.models import Pengaturan

META_TOKEN_KEY = "meta_access_token"
META_IG_ID_KEY = "meta_ig_user_id"
META_VER_KEY = "meta_api_version"
DEFAULT_META_VER = "v21.0"


def _set(s: OrmSession, kunci: str, nilai: str, catatan: str) -> None:
    row = s.get(Pengaturan, kunci)
    if row is None:
        s.add(Pengaturan(kunci=kunci, nilai=nilai, jenis="teks", kategori="integrasi", catatan=catatan, diperbarui=now_utc()))
    else:
        row.nilai = nilai
        row.diperbarui = now_utc()


def meta_kredensial(s: OrmSession) -> dict[str, str]:
    tok_row = s.get(Pengaturan, META_TOKEN_KEY)
    ig_row = s.get(Pengaturan, META_IG_ID_KEY)
    ver_row = s.get(Pengaturan, META_VER_KEY)
    token = dekripsi(tok_row.nilai) if tok_row and tok_row.nilai else ""
    ig_id = (ig_row.nilai or "").strip() if ig_row else ""
    versi = (ver_row.nilai or DEFAULT_META_VER).strip() if ver_row else DEFAULT_META_VER
    return {"token": token, "ig_user_id": ig_id, "versi": versi}


def ringkasan_meta(s: OrmSession) -> dict[str, Any]:
    k = meta_kredensial(s)
    return {
        "siap": bool(k["token"] and k["ig_user_id"]),
        "token_ada": bool(k["token"]),
        "token_samar": samarkan(k["token"]) if k["token"] else "",
        "ig_user_id": k["ig_user_id"],
        "versi": k["versi"],
    }


def simpan_meta(s: OrmSession, ig_user_id: str, versi: str, token: str | None) -> dict[str, Any]:
    _set(s, META_IG_ID_KEY, ig_user_id.strip(), "Instagram Business Account ID (Meta Graph API)")
    _set(s, META_VER_KEY, (versi or DEFAULT_META_VER).strip(), "Versi Meta Graph API")
    if token is not None and token.strip():
        _set(s, META_TOKEN_KEY, enkripsi(token.strip()), "Meta Graph API Access Token (terenkripsi)")
    s.commit()
    return ringkasan_meta(s)


def hapus_token_meta(s: OrmSession) -> dict[str, Any]:
    row = s.get(Pengaturan, META_TOKEN_KEY)
    if row:
        s.delete(row)
        s.commit()
    return ringkasan_meta(s)


def uji_meta(s: OrmSession, ig_user_id: str | None = None, versi: str | None = None, token: str | None = None) -> dict[str, Any]:
    k = meta_kredensial(s)
    tok = (token or "").strip() or k["token"]
    ig = (ig_user_id or "").strip() or k["ig_user_id"]
    ver = (versi or "").strip() or k["versi"]
    if not tok:
        return {"ok": False, "pesan": "Token akses Meta belum diisi."}
    target = ig or "me"
    try:
        with httpx.Client(timeout=15.0) as klien:
            r = klien.get(
                f"https://graph.facebook.com/{ver}/{target}",
                params={"fields": "id,username,name", "access_token": tok},
            )
        if r.status_code == 200:
            j = r.json()
            nama = j.get("username") or j.get("name") or j.get("id")
            return {"ok": True, "pesan": f"Terhubung ke Meta Graph API ({nama})."}
        err = r.json().get("error", {}).get("message", f"HTTP {r.status_code}")
        return {"ok": False, "pesan": f"Meta menolak: {err[:160]}"}
    except Exception as e:
        return {"ok": False, "pesan": f"Gagal terhubung ke Meta: {str(e)[:120]}"}
