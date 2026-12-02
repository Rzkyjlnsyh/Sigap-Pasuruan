"""Seed awal: taksonomi 21 kategori, sumber berita, klien pertama + OPD + akun resmi.

Port dari KATEGORI_AWAL + _isi_kategori_awal + _isi_pengaturan_awal + _isi_klien_awal
repo lama (semantik identik). Data OPD 2026: 62 OPD, 57 website, 104 akun sosmed.
"""
from __future__ import annotations

import json

from app.config import DATA_DIR
from app.db import now_utc
from app.models import (
    AkunSosmed,
    KataKunci,
    Kategori,
    Klien,
    Opd,
    OpdSitus,
    SitusPantau,
    Sumber,
)
from app.services.social_monitor import normal_username, urai_alamat

# Taksonomi 21 kategori — OPD penanggung jawab memakai nama resmi OPD 2026
KATEGORI_AWAL: list[tuple[str, str, str, int]] = [
    (r"\b(jalan rusak|jalan berlubang|perbaikan jalan|peningkatan jalan|jembatan|drainase|trotoar|aspal|infrastruktur|irigasi|tanggul|penerangan jalan|pju|jalan lingkar|pengecoran|pengaspalan)\b", "Infrastruktur jalan & jembatan", "Dinas Cipta Karya dan Tata Ruang", 48),
    (r"\b(sampah|tpa|tps|limbah|pencemaran|kebersihan|persampahan|bank sampah|pengelolaan sampah|bau tak sedap|sampah plastik)\b", "Sampah & lingkungan", "Dinas Lingkungan Hidup", 48),
    (r"\b(air bersih|pdam|perumdam|krisis air|sumur bor|sanitasi|mck|air minum|pipa air)\b", "Air bersih & sanitasi", "Dinas Lingkungan Hidup", 72),
    (r"\b(sekolah|siswa|guru|pendidikan|ppdb|beasiswa|madrasah|kurikulum|ujian nasional|dinas pendidikan|smk negeri|smpn|sdn|sman)\b", "Pendidikan", "Dinas Pendidikan", 72),
    (r"\b(puskesmas|rumah sakit|rsud|kesehatan|stunting|imunisasi|posyandu|dokter|vaksin|bpjs|dinas kesehatan)\b", "Kesehatan", "Dinas Kesehatan Daerah, Pengendalian Penduduk dan Keluarga Berencana", 48),
    (r"\b(ktp|kartu keluarga|akta|dukcapil|kependudukan|adminduk|akta kelahiran|e-ktp|identitas kependudukan)\b", "Adminduk & kependudukan", "Dinas Kependudukan dan Pencatatan Sipil", 72),
    (r"\b(perizinan|investasi|oss|dpmptsp|mal pelayanan publik|nib|kawasan industri|pier|izin usaha|penanaman modal)\b", "Perizinan & investasi", "Dinas Penanaman Modal dan Pelayanan Terpadu Satu Pintu", 72),
    (r"\b(bansos|bantuan sosial|pkh|blt|bpnt|dinas sosial|bantuan langsung|sembako|lansia|disabilitas|dinsos)\b", "Bantuan sosial", "Dinas Sosial, Pemberdayaan Perempuan dan Perlindungan Anak", 48),
    (r"\b(pungli|pungutan liar|gratifikasi|pelayanan publik|mal pelayanan|mpp|pelayanan lambat|antrean layanan|ombudsman)\b", "Pelayanan publik & pungli", "Inspektorat Daerah", 24),
    (r"\b(apbd|anggaran|lelang|tender|pengadaan|aset daerah|audit|bpk|pajak daerah|retribusi|bapenda|realisasi anggaran)\b", "Anggaran, pengadaan & aset", "Badan Keuangan dan Aset Daerah", 48),
    (r"\b(tata ruang|imb|pbg|alih fungsi lahan|sengketa lahan|sertifikat tanah|pertanahan|penataan ruang|rdtr)\b", "Tata ruang & lahan", "Dinas Cipta Karya dan Tata Ruang", 72),
    (r"\b(lalu lintas|terminal|angkutan|parkir|trayek|dishub|kemacetan|uji kir|bus|angkutan umum|perhubungan)\b", "Transportasi & lalu lintas", "Dinas Perhubungan", 48),
    (r"\b(banjir|longsor|kebakaran|bpbd|bencana|tanggap darurat|evakuasi|cuaca ekstrem|kekeringan|gempa|siaga bencana)\b", "Bencana & kedaruratan", "Badan Penanggulangan Bencana Daerah", 12),
    (r"\b(petani|pertanian|padi|panen|pupuk|ternak|perikanan|dispertan|hortikultura|pertanian tanaman pangan)\b", "Pertanian & peternakan", "Dinas Ketahanan Pangan, Pertanian dan Perikanan", 72),
    (r"\b(tenaga kerja|upah minimum|umk|disnaker|pelatihan kerja|umkm|koperasi|usaha mikro|kredit usaha|padat karya)\b", "Tenaga kerja & UMKM", "Dinas Ketenagakerjaan", 72),
    (r"\b(wisata|pariwisata|destinasi|festival|tradisi|cagar budaya|bromo|tretes|museum|disbudpar|kebudayaan|event daerah)\b", "Pariwisata & budaya", "Dinas Kebudayaan dan Pariwisata", 72),
    (r"\b(mutasi|pejabat|asn|pppk|cpns|kepegawaian|bkpsdm|promosi jabatan|disiplin asn|aparatur sipil)\b", "Kepegawaian & tata kelola", "Badan Kepegawaian dan Pengembangan Sumber Daya Manusia", 72),
    (r"\b(program unggulan|apresiasi|diapresiasi|penghargaan|peringkat|capaian|prokopim|launching|diresmikan|peresmian|groundbreaking|peletakan batu pertama)\b", "Program unggulan & branding", "Dinas Komunikasi dan Informatika", 72),
    (r"\b(lkpd|wtp|rapat paripurna|musrenbang|forum gabungan|sosialisasi|imbauan|edaran|rapat koordinasi|setda|pemerintah kabupaten pasuruan|pemkab pasuruan|bupati pasuruan|wakil bupati|sekda)\b", "Pemerintahan & pengumuman", "Sekretariat DPRD", 72),
    (r"\b(maling|dicuri|pencurian|tertipu|penipuan|curanmor|raib|dibobol|bobol|ditangkap|polres|polisi|kasus kriminal|narkoba|perampokan|penodongan|jalur tengkorak|kecelakaan lalu lintas)\b", "Keamanan & kriminalitas", "Satuan Polisi Pamong Praja", 24),
    (r"\b(muhammadiyah|nu |nahdlatul|ormas|keagamaan|masjid|pondok pesantren|kader|gereja|umat|pengajian|haul|tahlil)\b", "Sosial & keagamaan", "Badan Kesatuan Bangsa dan Politik", 96),
]

SUMBER_AWAL = [
    ("rss", "Bing News · pasuruan", "https://www.bing.com/news/search?q=pasuruan&format=RSS", 12),
    ("rss", "Kabarpas", "https://kabarpas.com/feed/", 6),
    ("rss", "Tribun Surabaya", "https://surabaya.tribunnews.com/rss", 6),
    ("rss", "Berita Jatim", "https://beritajatim.com/feed/", 6),
    ("rss", "Antara Jatim", "https://jatim.antaranews.com/rss/terkini.xml", 6),
    ("rss", "Antara Nasional", "https://www.antaranews.com/rss/terkini.xml", 6),
    ("rss", "Suara Surabaya", "https://www.suarasurabaya.net/feed/", 12),
    ("html", "Portal Pemkab Pasuruan", "https://www.pasuruankab.go.id/berita", 12),
]

KATA_KUNCI_AWAL = ["pasuruan", "pemkab pasuruan", "bupati pasuruan", "kabupaten pasuruan", "dinas pasuruan"]


def jalankan(s, kode_klien: str = "pemkab-pasuruan") -> None:
    """Isi nilai awal bila belum ada (idempoten)."""
    now = now_utc()
    # taksonomi: buat bila kosong, selaraskan nama OPD penanggung jawab bila berubah
    for i, (pola, topik, opd, sla) in enumerate(KATEGORI_AWAL):
        baris = s.query(Kategori).filter(Kategori.topik == topik).first()
        if baris is None:
            s.add(Kategori(pola=pola, topik=topik, opd=opd, sla_jam=sla, aktif=True,
                           urutan=i, dibuat=now, diubah=now))
        elif baris.opd != opd:
            baris.opd = opd
            baris.diubah = now
    # sumber berita
    for jenis, nama, url, interval in SUMBER_AWAL:
        if not s.query(Sumber).filter(Sumber.nama == nama).first():
            s.add(Sumber(jenis=jenis, nama=nama, url=url, aktif=True, interval_jam=interval,
                         catatan="sumber tervalidasi (uji 15 Okt 2026)"))
    # pengaturan
    from app.models import Pengaturan
    from app.services.settings import PENGATURAN_AWAL

    for kunci, nilai, jenis, kategori, catatan in PENGATURAN_AWAL:
        if s.get(Pengaturan, kunci) is None:
            s.add(Pengaturan(kunci=kunci, nilai=nilai, jenis=jenis, kategori=kategori, catatan=catatan))
    # klien pertama
    klien = s.query(Klien).filter(Klien.kode == kode_klien).first()
    if klien is None:
        klien = Klien(kode=kode_klien, nama="Pemerintah Kabupaten Pasuruan", aktif=True,
                      kuota_kata_kunci=30, kuota_akun=80, dibuat=now)
        s.add(klien)
        s.flush()
        for k in KATA_KUNCI_AWAL:
            s.add(KataKunci(klien_id=klien.id, kata=k, aktif=True, dibuat_oleh="sistem", dibuat=now))
    # OPD/website/akun: idempoten — menambah yang belum ada, tidak menghapus
    if klien is not None:
        _isi_opd_dari_json(s, klien.id)
        _selaraskan_opd_2026(s, klien.id)
    s.commit()


def _selaraskan_opd_2026(s, klien_id: int) -> None:
    """Lebur/ganti nama OPD lama → nama daftar 2026 (lihat services/opd2026.py)."""
    p = DATA_DIR / "opd_pasuruan.json"
    if not p.exists():
        return
    from app.services.opd2026 import selaraskan

    daftar = json.loads(p.read_text(encoding="utf-8")).get("opd", [])
    if daftar:
        selaraskan(s, klien_id, daftar)


def _isi_opd_dari_json(s, klien_id: int) -> None:
    """62 OPD 2026 dari daftar resmi + website + akun sosmed (IG/TikTok/FB/YouTube/X)."""
    p = DATA_DIR / "opd_pasuruan.json"
    if not p.exists():
        return
    data = json.loads(p.read_text(encoding="utf-8"))
    now = now_utc()

    for o in data.get("opd", []):
        opd = s.query(Opd).filter(Opd.klien_id == klien_id, Opd.nama == o["nama"]).first()
        if opd is None:
            opd = Opd(klien_id=klien_id, nama=o["nama"], jenis=o.get("jenis", "Lainnya"),
                      situs=o.get("situs", ""), aktif=True,
                      sumber="portal pasuruankab.go.id (daftar 2026)", dibuat=now)
            s.add(opd)
            s.flush()

        # Website resmi → OpdSitus + baris pantau awal
        situs_url = (o.get("situs") or "").strip()
        if situs_url.startswith("http"):
            situs = s.query(OpdSitus).filter(OpdSitus.opd_id == opd.id,
                                            OpdSitus.url == situs_url).first()
            if situs is None:
                situs = OpdSitus(opd_id=opd.id, nama="Portal Resmi", url=situs_url,
                                 jenis="utama", aktif=True,
                                 catatan="Daftar Website OPD 2026", dibuat=now)
                s.add(situs)
                s.flush()
                s.add(SitusPantau(opd_situs_id=situs.id, status="belum_dicek",
                                  dibuat=now, diubah=now))

        # Akun sosmed: format baru akun_daftar ([{url, pengikut}]) atau lama akun ([str])
        for item in (o.get("akun_daftar") or o.get("akun") or []):
            url = (item.get("url", "") if isinstance(item, dict) else str(item)).strip()
            if not url:
                continue
            a = urai_alamat(url)
            if not a:
                continue
            plat, user, url_final = a
            uname = normal_username(plat, user)
            if s.query(AkunSosmed).filter_by(klien_id=klien_id, platform=plat, username=uname).first():
                continue
            s.add(AkunSosmed(klien_id=klien_id, opd_id=opd.id, platform=plat,
                             username=uname, url=url_final, aktif=True,
                             asal="Daftar Website & Akun OPD 2026",
                             dibuat_oleh="sistem", dibuat=now))
