"""Konfigurasi penyedia AI (LLM) yang bisa diubah dari panel — tanpa deploy ulang.

Urutan sumber konfigurasi (yang pertama menang):
  1. tabel `pengaturan` kunci `llm_provider_*` (diisi admin dari UI, kunci terenkripsi);
  2. environment `SIGAP_LLM_API_URL` / `SIGAP_LLM_API_KEY` / `SIGAP_LLM_MODEL`;
  3. nilai bawaan aplikasi (DeepSeek).

Kunci API tidak pernah dikirim balik ke peramban: UI hanya menerima versi tersamar
dan status "sudah diisi". Semua perubahan dicatat di audit log oleh lapisan API.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy.orm import Session as OrmSession

from app.config import get_settings
from app.core.rahasia import dekripsi, enkripsi, samarkan
from app.models import Pengaturan

KUNCI_URL = "llm_provider_url"
KUNCI_MODEL = "llm_provider_model"
KUNCI_KEY = "llm_provider_key"
KODE_PROMPT = "llm_provider_prompt"


@dataclass(frozen=True)
class KonfigurasiAI:
    url: str
    model: str
    kunci: str
    sumber: str          # panel | environment | bawaan

    @property
    def siap(self) -> bool:
        return bool(self.url and self.kunci)


def _ambil(s: OrmSession, kunci: str) -> str:
    baris = s.get(Pengaturan, kunci)
    return (baris.nilai or "").strip() if baris else ""


def _simpan(s: OrmSession, kunci: str, nilai: str, catatan: str) -> None:
    baris = s.get(Pengaturan, kunci)
    if baris is None:
        s.add(Pengaturan(kunci=kunci, nilai=nilai, jenis="teks", kategori="ai", catatan=catatan))
    else:
        baris.nilai = nilai
        baris.catatan = catatan


def konfigurasi(s: OrmSession) -> KonfigurasiAI:
    """Konfigurasi efektif untuk satu sesi basis data."""
    st = get_settings()
    url_panel = _ambil(s, KUNCI_URL)
    model_panel = _ambil(s, KUNCI_MODEL)
    kunci_panel = dekripsi(_ambil(s, KUNCI_KEY))

    if kunci_panel or url_panel or model_panel:
        return KonfigurasiAI(
            url=url_panel or st.llm_api_url,
            model=model_panel or st.llm_model,
            kunci=kunci_panel or st.llm_api_key,
            sumber="panel",
        )
    if st.llm_api_key:
        return KonfigurasiAI(url=st.llm_api_url, model=st.llm_model,
                             kunci=st.llm_api_key, sumber="environment")
    return KonfigurasiAI(url=st.llm_api_url, model=st.llm_model, kunci="", sumber="bawaan")


def ringkasan(s: OrmSession) -> dict[str, Any]:
    """Data aman untuk UI pengaturan (tanpa kunci asli)."""
    k = konfigurasi(s)
    return {
        "url": k.url,
        "model": k.model,
        "siap": k.siap,
        "sumber": k.sumber,
        "kunci_samar": samarkan(k.kunci),
        "kunci_ada": bool(k.kunci),
        "dapat_diubah": True,
    }


def simpan(s: OrmSession, url: str, model: str, kunci: str | None) -> dict[str, Any]:
    """Simpan konfigurasi. `kunci` = None/"" berarti mempertahankan kunci lama."""
    _simpan(s, KUNCI_URL, url.strip(), "Alamat API penyedia AI (OpenAI-compatible)")
    _simpan(s, KUNCI_MODEL, model.strip(), "Nama model yang dipakai klasifikasi")
    if kunci:
        _simpan(s, KUNCI_KEY, enkripsi(kunci.strip()), "Kunci API penyedia AI (terenkripsi)")
    s.commit()
    return ringkasan(s)


def hapus_kunci(s: OrmSession) -> dict[str, Any]:
    _simpan(s, KUNCI_KEY, "", "Kunci API penyedia AI (terenkripsi)")
    s.commit()
    return ringkasan(s)


def uji(s: OrmSession, url: str | None = None, model: str | None = None,
        kunci: str | None = None) -> dict[str, Any]:
    """Panggil provider dengan prompt sangat kecil untuk memastikan kunci & model sah.

    Memakai nilai yang dikirim (bila ada) agar admin bisa menguji sebelum menyimpan.
    """
    k = konfigurasi(s)
    url_uji = (url or k.url).strip()
    model_uji = (model or k.model).strip()
    kunci_uji = (kunci or "").strip() or k.kunci
    if not kunci_uji:
        return {"ok": False, "pesan": "Kunci API belum diisi."}
    if not url_uji:
        return {"ok": False, "pesan": "Alamat API belum diisi (SIGAP_LLM_API_URL)."}
    body = {
        "model": model_uji,
        "messages": [{"role": "user", "content": "Balas satu kata: siap"}],
        "max_tokens": 8,
        "temperature": 0,
    }
    try:
        with httpx.Client(timeout=25.0) as klien:
            r = klien.post(url_uji, json=body, headers={"Authorization": f"Bearer {kunci_uji}"})
    except httpx.HTTPError as e:
        return {"ok": False, "pesan": f"Tidak dapat menghubungi penyedia: {str(e)[:140]}"}
    if r.status_code != 200:
        return {"ok": False, "status": r.status_code,
                "pesan": f"HTTP {r.status_code}: {r.text[:160]}"}
    return {"ok": True, "status": 200, "model": model_uji,
            "pesan": f"Terhubung. Model {model_uji} menjawab."}
