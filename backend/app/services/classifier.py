"""Klasifikasi lapisan-1 (cepat, gratis): leksikon + gazetteer + taksonomi regex.

Port dari sigap_core.py (NEG/NEG_KUAT/POS, POI, klasifikasi_leksikon) dengan
perbaikan: pola leksikon dikompilasi sekali, gazetteer di-cache per proses.
"""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from typing import Any

from app.config import DATA_DIR

# ------------------------------------------------------------------ leksikon
_NEG = r"\b(rusak|kerusakan|banjir|macet|kemacetan|keluhan|mengeluh|mengeluhkan|dikeluhkan|kritik|kritisi|disorot|protes|demo|korupsi|dugaan|diduga|kasus|tersangka|kecelakaan|kebakaran|longsor|terlambat|telat|gagal|batal|ditolak|ditutup|kotor|tergenang|ambruk|roboh|pungli|pungutan liar|sengketa|tuntut|menggugat|lambat|kekurangan|minim|belum tuntas|tak layak|tidak layak|krisis|darurat|resah|terdampak|mengancam|tewas|meninggal|dilarang|blokir|rugi|bangkrut|dipanggil|diperiksa|penyimpangan|pelanggaran|ilegal|maling|dicuri|pencurian|tertipu|penipuan|raib|dibobol|rawan|terlantar|langka|mahal|memburuk|melemah|menurun|anjlok|turun drastis|belum teratasi|belum terselesaikan|pencemaran|tambang ilegal)\b"
_NEG_KUAT = r"\b(korupsi|tersangka|pungli|pungutan liar|tewas|meninggal|kebakaran besar|krisis|skandal|suap|penyimpangan|laporan dugaan|jalur tengkorak|darurat|ilegal|maling|dicuri|tertipu|narkoba)\b"
_POS = r"\b(apresiasi|diapresiasi|berhasil|sukses|juara|menang|penghargaan|award|terbaik|unggul|capaian|meningkat|naik|bantuan|diresmikan|dibangun|beroperasi|manfaat|terima kasih|dukung|dukungan|sinergi|kolaborasi|inovasi|transparan|gratis|percepat|tuntas|selesai|rampung|launching|layak|positif|pujian|bersih|aman|tertib|melayani|memudahkan|terobosan|digitalisasi|e-government|alhamdulillah|bersyukur|syukur|harapan baru|membantu|terbantu|berkah|lega|berhasil dipadamkan|sudah padam|pulih|kembali normal)\b"

RE_NEG = re.compile(_NEG)
RE_NEG_KUAT = re.compile(_NEG_KUAT)
RE_POS = re.compile(_POS)

POI: dict[str, tuple[str, str]] = {
    "alun alun bangil": ("Bangil", "Alun-alun Bangil"),
    "alun-alun bangil": ("Bangil", "Alun-alun Bangil"),
    "patung sapi": ("Pandaan", "Simpang Empat Patung Sapi"),
    "pier": ("Gempol", "Kawasan Industri PIER"),
    "penanjakan": ("Tosari", "Penanjakan Bromo"),
    "tretes": ("Prigen", "Kawasan Wisata Tretes"),
    "terminal pandaan": ("Pandaan", "Terminal Pandaan"),
    "pasar pandaan": ("Pandaan", "Pasar Pandaan"),
    "rsud bangil": ("Bangil", "RSUD Bangil"),
    "rumah sakit umum daerah bangil": ("Bangil", "RSUD Bangil"),
    "tol gempol": ("Gempol", "Tol Gempol"),
    "simpang empat": ("Pandaan", "Simpang Empat Pandaan"),
    "kawasan industri": ("Gempol", "Kawasan Industri"),
    "tugu": ("Pandaan", "Tugu/Simpang"),
}

BULAN = {
    "Januari": 1, "Februari": 2, "Maret": 3, "April": 4, "Mei": 5, "Juni": 6,
    "Juli": 7, "Agustus": 8, "September": 9, "Oktober": 10, "November": 11, "Desember": 12,
}


# ------------------------------------------------------------------ normalisasi
def norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", s or "").lower()
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def tanpa_html(s: str | None) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = re.sub(r"<[^>]*$", "", s)
    return re.sub(r"\s+", " ", s.replace("&nbsp;", " ")).strip()


def cocok_kata_kunci(teks_norm: str, kata: str) -> bool:
    """Frasa utuh, atau semua kata kata-kunci muncul (urutan bebas)."""
    k = norm(kata)
    if not k:
        return False
    if re.search(r"\b" + re.escape(k) + r"\b", teks_norm):
        return True
    return all(re.search(r"\b" + re.escape(t) + r"\b", teks_norm) for t in k.split())


# ------------------------------------------------------------------ gazetteer
@lru_cache(maxsize=1)
def muat_gazetteer() -> tuple[dict, dict[str, str], dict[str, list[str]]]:
    """wilayah asli, {kecamatan_norm: nama}, {desa_norm: [kecamatan]}."""
    p = DATA_DIR / "wilayah.json"
    wilayah: dict = {}
    if p.exists():
        wilayah = json.loads(p.read_text(encoding="utf-8"))
    kec = {norm(k): k for k in wilayah}
    desa: dict[str, list[str]] = {}
    for k, v in wilayah.items():
        for d in v.get("desa", []):
            desa.setdefault(norm(d), []).append(k)
    return wilayah, kec, desa


# ------------------------------------------------------------------ klasifikasi
def klasifikasi_leksikon(
    judul: str,
    ringkas: str,
    kategori_asli: str,
    kategori: list[dict[str, Any]],
    amb: dict[str, Any],
) -> dict[str, Any]:
    """Jalur murah (T1): topik dari taksonomi + sentimen leksikon + lokasi gazetteer.

    `kategori` = daftar baris tabel kategori aktif (dict dengan pola/topik/opd/id).
    Pola regex dikompilasi per pemanggilan — taksonomi bisa berubah saat runtime.
    """
    teks = f"{judul} {ringkas} {kategori_asli}".lower()
    topik, opd, kid = "Lain-lain / belum terklasifikasi", "Lintas OPD", None
    for k in kategori:
        try:
            if re.search(k["pola"], teks):
                topik, opd, kid = k["topik"], k["opd"], k["id"]
                break
        except re.error:
            continue  # pola rusak di DB → lewati, jangan jatuhkan pipeline

    neg = len(RE_NEG.findall(teks))
    neg_kuat = len(RE_NEG_KUAT.findall(teks))
    pos = len(RE_POS.findall(teks))
    skor = (neg + 2 * neg_kuat) - pos
    if skor >= float(amb.get("skor_negatif", 2)):
        sent = "negatif"
    elif skor <= float(amb.get("skor_positif", -1)):
        sent = "positif"
    else:
        sent = "netral"
    keyakinan = min(0.95, 0.45 + 0.12 * abs(skor)) if sent != "netral" else 0.4

    _, kec, desa = muat_gazetteer()
    lok, presisi, bukti = "", "T4", ""
    for poin, (kecamatan, label) in POI.items():
        if poin in teks:
            lok, presisi, bukti = kecamatan, "T1", label
            break
    if not lok:
        for d, kecs in desa.items():
            if d and len(d) > 3 and re.search(r"\b" + re.escape(d) + r"\b", teks) and d not in kec:
                lok, presisi, bukti = kecs[0], "T2", d
                break
    if not lok:
        for k in kec:
            if re.search(r"\b" + re.escape(k) + r"\b", teks):
                lok, presisi, bukti = kec[k], "T3", kec[k]
                break

    tl = norm(f"{judul} {ringkas}")
    kota = bool(re.search(r"\bkota pasuruan\b", tl))
    kab = bool(re.search(r"\b(kabupaten pasuruan|pemkab|pemkab pasuruan)\b", tl))
    wilayah_jenis = (
        "Kota & Kabupaten" if (kota and kab) else ("Kabupaten" if kab else ("Kota" if kota else "Tidak disebut"))
    )
    fokus = (
        "Pemkab & OPD"
        if re.search(r"\b(pemkab|pemerintah kabupaten|bupati|wakil bupati|sekda|dinas|diskominfo|opd|kecamatan|puskesmas|rsud|kelurahan|desa)\b", tl)
        else "Umum & wilayah"
    )
    return {
        "topik": topik, "opd": opd, "kode_kategori": kid,
        "sentimen": sent, "sentimen_leksikon": sent, "skor_leksikon": round(skor, 2),
        "keyakinan": keyakinan, "lokasi": lok, "presisi": presisi, "lokasi_bukti": bukti,
        "wilayah_jenis": wilayah_jenis, "fokus": fokus,
    }
