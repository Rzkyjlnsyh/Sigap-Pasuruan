"""Konfigurasi mesin crawler per tenant (multi-tenant override atas bawaan global)."""
from __future__ import annotations

import json
from typing import Any

from app.models import Klien

KONFIG_CRAWLER_BAWAAN: dict[str, Any] = {
    "berita_aktif": True,
    "situs_opd_aktif": True,
    "youtube_aktif": True,
    "meta_aktif": True,
    "muse_aktif": True,
    "ai_aktif": True,
    "youtube_maks_kata": 25,
    "youtube_jeda_detik": 2.0,
    "situs_maks_per_siklus": 15,
    "situs_hari": 60,
    "sosmed_ai_maks_item": 40,
}

_BATAS_ANGKA: dict[str, tuple[float, float, type]] = {
    "youtube_maks_kata": (1, 200, int),
    "youtube_jeda_detik": (0.5, 30.0, float),
    "situs_maks_per_siklus": (1, 100, int),
    "situs_hari": (1, 365, int),
    "sosmed_ai_maks_item": (5, 200, int),
}

_KUNCI_BOOL = (
    "berita_aktif",
    "situs_opd_aktif",
    "youtube_aktif",
    "meta_aktif",
    "muse_aktif",
    "ai_aktif",
)


def baca_konfig_crawler(klien: Klien | None, amb: dict[str, Any] | None = None) -> dict[str, Any]:
    """Gabungkan nilai bawaan global dengan override khusus tenant."""
    hasil = dict(KONFIG_CRAWLER_BAWAAN)
    if amb:
        if "youtube_maks_kata_per_run" in amb:
            hasil["youtube_maks_kata"] = int(amb["youtube_maks_kata_per_run"])
        if "youtube_jeda_detik" in amb:
            hasil["youtube_jeda_detik"] = float(amb["youtube_jeda_detik"])
        if "situs_maks_per_siklus" in amb:
            hasil["situs_maks_per_siklus"] = int(amb["situs_maks_per_siklus"])
        if "situs_hari" in amb:
            hasil["situs_hari"] = int(amb["situs_hari"])
        if "sosmed_ai_maks_item" in amb:
            hasil["sosmed_ai_maks_item"] = int(amb["sosmed_ai_maks_item"])
    if klien is None:
        return hasil
    raw = (klien.konfig_crawler or "").strip()
    if not raw or raw == "{}":
        return hasil
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            return hasil
    except json.JSONDecodeError:
        return hasil
    for k in _KUNCI_BOOL:
        if k in data:
            hasil[k] = bool(data[k])
    for k, (lo, hi, tipe) in _BATAS_ANGKA.items():
        if k in data:
            try:
                v = tipe(data[k])
                hasil[k] = max(tipe(lo), min(tipe(hi), v))
            except (TypeError, ValueError):
                pass
    return hasil


def validasi_konfig_crawler(data: dict[str, Any]) -> dict[str, Any]:
    """Validasi payload JSON konfigurasi crawler tenant sebelum disimpan."""
    if not isinstance(data, dict):
        raise ValueError("Konfigurasi crawler harus berupa objek JSON.")
    bersih: dict[str, Any] = {}
    for k in _KUNCI_BOOL:
        if k in data:
            bersih[k] = bool(data[k])
    for k, (lo, hi, tipe) in _BATAS_ANGKA.items():
        if k in data and data[k] is not None and data[k] != "":
            try:
                v = tipe(data[k])
            except (TypeError, ValueError) as e:
                raise ValueError(f"Nilai {k} harus berupa angka.") from e
            if v < lo or v > hi:
                raise ValueError(f"Nilai {k} harus antara {lo} dan {hi}.")
            bersih[k] = v
    return bersih
