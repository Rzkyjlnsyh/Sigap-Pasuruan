"""Layanan pengaturan (tabel `pengaturan`) — sumber nilai operasional, bukan hardcode."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session as OrmSession

from app.db import now_utc
from app.models import Pengaturan

# Kunci internal terenkripsi (dikelola lewat panel khusus AI & Integrasi, disembunyikan dari tabel umum)
KUNCI_RAHASIA_PREFIX = ("llm_provider_", "meta_")
# Kunci lama yang sudah tidak dipakai setelah beralih ke YouTube publik & panel AI terpusat
KUNCI_USANG = {"youtube_kuota_harian", "youtube_hari", "youtube_komentar_video", "llm_model"}

_INTERVAL_RE = re.compile(r"^every:(\d+)(m|h)$", re.IGNORECASE)

# Nilai awal — port dari PENGATURAN_AWAL repo lama + parameter konektor baru.
PENGATURAN_AWAL: list[tuple[str, str, str, str, str]] = [
    ("skor_negatif", "2", "angka", "sentimen", "Ambang skor leksikon agar dinilai negatif"),
    ("skor_positif", "-1", "angka", "sentimen", "Ambang skor leksikon agar dinilai positif"),
    ("llm_aktif", "1", "benar_salah", "ai", "Pakai model bahasa (DeepSeek) untuk sentimen, target, urgensi & NER"),
    ("llm_batch", "20", "angka", "ai", "Jumlah berita/konten per satu panggilan AI"),
    ("llm_batas_item_per_run", "400", "angka", "ai", "Batas jumlah berita yang dikirim ke AI tiap pipeline"),
    ("sosmed_ai_maks_item", "40", "angka", "ai", "Batas konten sosmed yang dinilai AI tiap siklus per klien"),
    ("llm_batas_biaya_harian", "50000", "angka", "ai", "Batas biaya AI harian global (Rp) — berhenti bila terlampaui"),
    ("tarif_masuk_per_1k", "4", "angka", "ai", "Tarif token masuk (Rp per 1.000 token)"),
    ("tarif_keluar_per_1k", "16", "angka", "ai", "Tarif token keluar (Rp per 1.000 token)"),
    ("prompt_versi", "v1", "teks", "ai", "Versi prompt — ganti bila prompt berubah agar cache & audit akurat"),
    ("panen_toleransi_menit", "90", "angka", "jadwal", "Toleransi keterlambatan sebelum sumber dianggap jatuh tempo"),
    ("sosmed_target_posting_30h", "12", "angka", "sosmed", "Target jumlah posting per akun per 30 hari"),
    ("sosmed_jeda_detik", "4", "angka", "sosmed", "Jeda antar-permintaan ke platform sosmed (detik)"),
    ("youtube_maks_kata_per_run", "25", "angka", "sosmed", "Bawaan maksimal kata kunci dicari di YouTube per siklus"),
    ("youtube_jeda_detik", "2", "angka", "sosmed", "Bawaan jeda antar pencarian YouTube (detik)"),
    ("alert_kali_rata", "3", "angka", "alert", "Agen krisis: negatif 24 jam >= kali lipat rata-rata 7 hari"),
    ("alert_kepatuhan_hari", "7", "angka", "alert", "Agen kepatuhan: akun OPD tanpa posting >= N hari dilaporkan"),
    ("ringkas_pagi_jam", "6", "angka", "alert", "Ringkasan pagi dibuat pada pipeline sebelum jam ini + 3 (WIB)"),
    ("sosmed_viral_interaksi", "500", "angka", "alert", "Agen krisis: posting negatif dengan interaksi >= ini = viral"),
    ("sosmed_viral_tayang", "10000", "angka", "alert", "Agen krisis: posting negatif dengan tayangan >= ini = viral"),
    ("isu_min_item", "2", "angka", "isu", "Minimal berita dalam 14 hari agar jadi klaster isu"),
    ("isu_kritis_skor", "4", "angka", "isu", "Skor negatif minimal agar item dihitung kritis"),
    ("alert_negatif_min", "3", "angka", "alert", "Jumlah berita negatif satu topik dalam 24 jam untuk alert"),
    ("alert_urgensi_min", "4", "angka", "alert", "Urgensi minimal (1-5) untuk memicu alert"),
    ("jadwal_pipeline", "06:00,17:00", "teks", "jadwal", "Jadwal tarik berita & website OPD (WIB)"),
    ("jadwal_laporan", "06:20", "teks", "jadwal", "Jadwal pembuatan laporan PDF otomatis (WIB)"),
    ("jadwal_sosmed", "07:30,19:30", "teks", "jadwal", "Jadwal tarik YouTube, Meta & TikTok Muse (WIB)"),
    ("jadwal_koran", "05:00", "teks", "jadwal", "Jadwal kirim ringkasan Kabar Pagi (WIB)"),
    ("jadwal_cadangan", "02:15", "teks", "jadwal", "Jadwal cadangan basis data otomatis harian (WIB)"),
    ("jadwal_lembar", "04:15,16:15", "teks", "jadwal", "Jadwal impor spreadsheet Muse TikTok (WIB)"),
    ("situs_interval_jam", "11", "angka", "jadwal", "Jeda minimal pembacaan ulang website OPD (jam)"),
    ("situs_hari", "60", "angka", "jadwal", "Rentang hari terbitan website OPD yang diambil"),
    ("situs_jeda_detik", "1", "angka", "jadwal", "Jeda antar-website OPD saat dibaca (detik)"),
    ("situs_maks_per_siklus", "15", "angka", "jadwal", "Batas website OPD dibaca tiap siklus pipeline"),
    ("laporan_bulanan_hari", "1", "angka", "jadwal", "Tanggal (1-28) pembuatan laporan bulanan"),
    ("retensi_harian", "14", "angka", "laporan", "Jumlah laporan harian yang disimpan"),
    ("retensi_mingguan", "8", "angka", "laporan", "Jumlah laporan mingguan yang disimpan"),
    ("retensi_bulanan", "6", "angka", "laporan", "Jumlah laporan bulanan yang disimpan"),
    ("retensi_koran", "45", "angka", "laporan", "Jumlah edisi Kabar Pagi yang disimpan"),
    ("cadangan_retensi", "14", "angka", "jadwal", "Jumlah cadangan harian basis data yang disimpan"),
    ("email_penerima", "", "teks", "notifikasi", "Alamat email penerima ringkasan (kosong = tidak dikirim)"),
    ("wa_penerima", "", "teks", "notifikasi", "Nomor WA penerima ringkasan (kosong = tidak dikirim)"),
    ("instansi", "Pemerintah Kabupaten Pasuruan", "teks", "umum", "Nama instansi pada kop laporan"),
    ("kop_baris2", "Dinas Komunikasi dan Informatika", "teks", "umum", "Baris kedua kop laporan"),
    ("kop_alamat", "", "teks", "umum", "Alamat instansi di kop laporan (kosong = tidak dicetak)"),
    ("kop_kontak", "", "teks", "umum", "Telepon/surel/laman di kop laporan (kosong = tidak dicetak)"),
    ("kop_nomor_awal", "001", "teks", "umum", "Nomor dokumen awal laporan"),
    ("penanda_tangan", "", "teks", "umum", "Jabatan penanda tangan laporan (kosong = tidak dicetak)"),
    ("kota_dokumen", "Pasuruan", "teks", "umum", "Kota pada blok tanda tangan laporan"),
    ("dasbor_url", "", "teks", "umum", "Alamat dasbor (untuk tautan di ringkasan pagi)"),
]


def kunci_tersembunyi(kunci: str) -> bool:
    return kunci in KUNCI_USANG or any(kunci.startswith(p) for p in KUNCI_RAHASIA_PREFIX)


def parse_spesifikasi_jadwal(spec: str) -> dict[str, Any]:
    """Urai & validasi spesifikasi jadwal fleksibel:
      * 'off' / ''              -> nonaktif (pause)
      * 'every:30m' / 'every:2h'-> interval berkala
      * 'cron:0 */2 * * *'      -> ekspresi crontab 5-kolom (WIB)
      * '06:00,17:00'           -> jam harian WIB
    """
    teks = (spec or "").strip()
    if not teks or teks.lower() in ("off", "pause", "nonaktif", "-"):
        return {"mode": "off", "crons": [], "menit": None}

    m = _INTERVAL_RE.match(teks)
    if m:
        angka, unit = int(m.group(1)), m.group(2).lower()
        menit = angka if unit == "m" else angka * 60
        if menit < 5 or menit > 1440:
            raise ValueError("Interval jadwal harus antara 5 menit (every:5m) hingga 24 jam (every:24h).")
        return {"mode": "interval", "crons": [], "menit": menit}

    if teks.lower().startswith("cron:"):
        ekspresi = teks[5:].strip()
        bagian = ekspresi.split()
        if len(bagian) != 5:
            raise ValueError("Format cron harus tepat 5 kolom, contoh: cron:0 */2 * * *")
        from apscheduler.triggers.cron import CronTrigger

        try:
            CronTrigger.from_crontab(ekspresi, timezone="Asia/Jakarta")
        except ValueError as e:
            raise ValueError(f"Ekspresi cron tidak valid: {e}") from e
        return {"mode": "cron", "crons": [ekspresi], "menit": None}

    crons = jadwal_ke_cron(teks)
    if not crons:
        raise ValueError(
            "Format jadwal tidak valid. Gunakan jam WIB (contoh: 06:00,17:00), "
            "interval (every:30m / every:2h), cron (cron:0 */2 * * *), atau 'off'."
        )
    return {"mode": "harian", "crons": crons, "menit": None}


def ambang(s: OrmSession) -> dict[str, Any]:
    """Seluruh pengaturan sebagai dict bertipe benar (angka/benar-salah/teks)."""
    out: dict[str, Any] = {}
    for r in s.query(Pengaturan).all():
        v: Any = r.nilai
        if r.jenis == "angka":
            try:
                f = float(v)
                v = int(f) if f == int(f) else f
            except (TypeError, ValueError):
                v = 0
        elif r.jenis == "benar_salah":
            v = str(v).lower() in ("1", "true", "ya", "on")
        out[r.kunci] = v
    # default untuk kunci yang belum ada — mencegah KeyError pada instalasi baru
    for kunci, nilai, jenis, _kat, _cat in PENGATURAN_AWAL:
        if kunci not in out:
            if jenis == "angka":
                f = float(nilai)
                out[kunci] = int(f) if f == int(f) else f
            elif jenis == "benar_salah":
                out[kunci] = nilai in ("1", "true", "ya")
            else:
                out[kunci] = nilai
    return out


def set_pengaturan(s: OrmSession, kunci: str, nilai: str, aktor: str = "sistem", ip: str = "") -> None:
    row = s.get(Pengaturan, kunci)
    if row is None:
        # Otomatis buat bila termasuk PENGATURAN_AWAL yang baru ditambahkan
        cocok = next((x for x in PENGATURAN_AWAL if x[0] == kunci), None)
        if not cocok:
            raise KeyError(f"pengaturan tidak dikenal: {kunci}")
        row = Pengaturan(kunci=cocok[0], nilai=cocok[1], jenis=cocok[2], kategori=cocok[3], catatan=cocok[4])
        s.add(row)
        s.flush()

    bersih = str(nilai).strip()[:200]
    if row.jenis == "angka":
        try:
            float(bersih)
        except ValueError as e:
            raise ValueError(f"Nilai untuk {kunci} harus berupa angka.") from e
    elif row.jenis == "benar_salah":
        if bersih.lower() not in ("0", "1", "true", "false", "ya", "tidak", "on", "off"):
            raise ValueError(f"Nilai untuk {kunci} harus 1 (aktif) atau 0 (nonaktif).")
        bersih = "1" if bersih.lower() in ("1", "true", "ya", "on") else "0"
    if kunci.startswith("jadwal_"):
        parse_spesifikasi_jadwal(bersih)

    lama = row.nilai
    row.nilai = bersih
    row.diperbarui = now_utc()
    from app.core.audit import catat_audit

    catat_audit(s, aktor, "ubah_pengaturan", kunci, lama, bersih, ip)


def tambah_pengaturan(s: OrmSession, kunci: str, nilai: str, jenis: str, kategori: str, catatan: str) -> None:
    from sqlalchemy import select

    if s.execute(select(Pengaturan).where(Pengaturan.kunci == kunci)).scalar_one_or_none():
        raise ValueError(f"pengaturan {kunci} sudah ada")
    s.add(Pengaturan(kunci=kunci, nilai=nilai[:200], jenis=jenis, kategori=kategori, catatan=catatan[:200]))


def jadwal_ke_cron(jam_csv: str) -> list[str]:
    """'06:00,17:00' → ['0 6 * * *', '0 17 * * *'] (dipakai scheduler, zona WIB)."""
    hasil = []
    for bagian in (jam_csv or "").split(","):
        bagian = bagian.strip()
        if ":" not in bagian:
            continue
        hh, mm = bagian.split(":", 1)
        if hh.isdigit() and mm.isdigit() and 0 <= int(hh) < 24 and 0 <= int(mm) < 60:
            hasil.append(f"{int(mm)} {int(hh)} * * *")
    return hasil
