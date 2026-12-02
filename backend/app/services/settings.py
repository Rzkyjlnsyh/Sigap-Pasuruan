"""Layanan pengaturan (tabel `pengaturan`) — sumber nilai operasional, bukan hardcode."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session as OrmSession

from app.db import now_utc
from app.models import Pengaturan

# Nilai awal — port dari PENGATURAN_AWAL repo lama (semantik identik).
PENGATURAN_AWAL: list[tuple[str, str, str, str, str]] = [
    ("skor_negatif", "2", "angka", "sentimen", "Ambang skor leksikon agar dinilai negatif"),
    ("skor_positif", "-1", "angka", "sentimen", "Ambang skor leksikon agar dinilai positif"),
    ("llm_aktif", "1", "benar_salah", "ai", "Pakai model bahasa untuk sentimen, target, urgensi & NER"),
    ("llm_model", "deepseek-chat", "teks", "ai", "Model bahasa untuk klasifikasi lanjutan (harus didukung SIGAP_LLM_API_URL)"),
    ("llm_batch", "20", "angka", "ai", "Jumlah berita per satu panggilan LLM"),
    ("llm_batas_item_per_run", "400", "angka", "ai", "Batas jumlah berita yang dikirim ke LLM tiap pipeline"),
    ("llm_batas_biaya_harian", "50000", "angka", "ai", "Batas biaya AI harian (Rp) — pipeline berhenti bila terlampaui"),
    ("tarif_masuk_per_1k", "4", "angka", "ai", "Tarif token masuk (Rp per 1.000 token)"),
    ("tarif_keluar_per_1k", "16", "angka", "ai", "Tarif token keluar (Rp per 1.000 token)"),
    ("prompt_versi", "v1", "teks", "ai", "Versi prompt — ganti bila prompt berubah agar cache & audit benar"),
    ("panen_toleransi_menit", "90", "angka", "jadwal", "Toleransi keterlambatan sebelum sumber dianggap jatuh tempo"),
    ("sosmed_target_posting_30h", "12", "angka", "sosmed", "Target jumlah posting per akun per 30 hari"),
    ("sosmed_jeda_detik", "4", "angka", "sosmed", "Jeda antar-permintaan ke platform sosmed (detik)"),
    ("alert_kali_rata", "3", "angka", "alert", "Agen krisis: negatif 24 jam >= kali lipat rata-rata 7 hari"),
    ("alert_kepatuhan_hari", "7", "angka", "alert", "Agen kepatuhan: akun OPD tanpa posting >= N hari dilaporkan"),
    ("ringkas_pagi_jam", "6", "angka", "alert", "Ringkasan pagi dibuat pada pipeline sebelum jam ini + 3 (WIB)"),
    ("sosmed_viral_interaksi", "500", "angka", "alert", "Agen krisis: posting negatif dengan interaksi >= ini = viral"),
    ("sosmed_viral_tayang", "10000", "angka", "alert", "Agen krisis: posting negatif dengan tayangan >= ini = viral"),
    ("youtube_kuota_harian", "8000", "angka", "sosmed", "Batas unit kuota YouTube Data API per hari"),
    ("youtube_hari", "2", "angka", "sosmed", "Rentang pencarian video YouTube (hari ke belakang)"),
    ("youtube_komentar_video", "8", "angka", "sosmed", "Jumlah video teratas yang komentarnya diambil"),
    ("isu_min_item", "2", "angka", "isu", "Minimal berita dalam 14 hari agar jadi klaster isu"),
    ("isu_kritis_skor", "4", "angka", "isu", "Skor negatif minimal agar item dihitung kritis"),
    ("alert_negatif_min", "3", "angka", "alert", "Jumlah berita negatif satu topik dalam 24 jam untuk alert"),
    ("alert_urgensi_min", "4", "angka", "alert", "Urgensi minimal (1-5) untuk memicu alert"),
    ("jadwal_pipeline", "06:00,17:00", "teks", "jadwal", "Jam jalankan pipeline harian (WIB, koma terpisah)"),
    ("jadwal_laporan", "06:20", "teks", "jadwal", "Jam bangun laporan harian otomatis (WIB)"),
    ("jadwal_sosmed", "07:30,19:30", "teks", "jadwal", "Jam tarik data sosmed (WIB)"),
    ("jadwal_koran", "05:00", "teks", "jadwal", "Jam kirim Kabar Pagi (WIB)"),
    ("jadwal_cadangan", "02:15", "teks", "jadwal", "Jam cadangan basis data harian (WIB)"),
    ("jadwal_lembar", "04:15,16:15", "teks", "jadwal", "Jam impor lembar pengumpul sosmed (WIB)"),
    ("situs_interval_jam", "11", "angka", "jadwal", "Jeda minimal pembacaan ulang website OPD (jam)"),
    ("situs_hari", "60", "angka", "jadwal", "Rentang hari terbitan website OPD yang diambil"),
    ("situs_jeda_detik", "1", "angka", "jadwal", "Jeda antar-website OPD saat dibaca (detik)"),
    ("situs_maks_per_siklus", "15", "angka", "jadwal", "Batas website OPD dibaca tiap siklus pipeline (sisanya siklus berikutnya)"),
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
        raise KeyError(f"pengaturan tidak dikenal: {kunci}")
    lama = row.nilai
    row.nilai = str(nilai)[:200]
    row.diperbarui = now_utc()
    from app.core.audit import catat_audit

    catat_audit(s, aktor, "ubah_pengaturan", kunci, lama, str(nilai), ip)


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
