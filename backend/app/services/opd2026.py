"""Selaraskan direktori OPD dengan "Daftar Website OPD 2026".

Masalah yang diselesaikan: daftar 2026 melebur/mengganti nama OPD lama. Tanpa
penyelarasan, tabel `opd` berisi dua baris untuk satu instansi (nama lama +
nama baru) sehingga "Kinerja OPD" dan "Rating Sosmed" terpecah dan laporan
menyebut instansi yang sudah tidak ada.

Aturan (idempoten, aman diulang):
  * nama lama yang punya pengganti → diganti nama bila pengganti belum ada,
    atau dilebur (akun & situs dipindah, baris lama dinonaktifkan) bila sudah ada;
  * OPD di luar daftar 2026 dinonaktifkan hanya bila tidak punya akun aktif
    (riwayat & artikel tetap tersimpan; `aktif=0` menyembunyikan dari daftar);
  * akun Instagram/TikTok mengikuti daftar 2026, termasuk jumlah pengikut;
  * akun platform sama yang tidak ada di daftar dinonaktifkan hanya bila belum
    pernah punya konten (agar riwayat tidak hilang).
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.db import now_utc
from app.models import AkunSosmed, KontenSosmed, Opd, OpdSitus
from app.services.social_monitor import normal_username, urai_alamat

# Nama lama (portal) → nama pada daftar Website OPD 2026.
PETA_NAMA_2026: dict[str, str] = {
    "Dinas Sosial": "Dinas Sosial, Pemberdayaan Perempuan dan Perlindungan Anak",
    "Dinas Pendidikan dan Kebudayaan": "Dinas Pendidikan",
    "Dinas Bina Marga dan Bina Kontruksi": "Dinas Sumber Daya Air, Bina Marga dan Bina Konstruksi",
    "Dinas Sumber Daya Air, Cipta Karya, dan Tata Ruang": "Dinas Cipta Karya dan Tata Ruang",
    "Dinas Pemberdayaan Perempuan, Perlindungan Anak, Pengendalian Penduduk dan Keluarga Berencana":
        "Dinas Kesehatan Daerah, Pengendalian Penduduk dan Keluarga Berencana",
    "Dinas Kesehatan": "Dinas Kesehatan Daerah, Pengendalian Penduduk dan Keluarga Berencana",
    "Dinas Ketahanan Pangan dan Pertanian": "Dinas Ketahanan Pangan, Pertanian dan Perikanan",
    "Dinas Perikanan": "Dinas Ketahanan Pangan, Pertanian dan Perikanan",
    "Dinas Koperasi Usaha Kecil dan Menengah":
        "Dinas Koperasi Usaha Kecil Menengah Perindustrian dan Perdagangan",
    "Dinas Perindustrian dan Perdagangan":
        "Dinas Koperasi Usaha Kecil Menengah Perindustrian dan Perdagangan",
    "Dinas Pariwisata": "Dinas Kebudayaan dan Pariwisata",
    "Badan Penanggulangan Bencana Daerah (BPBD)": "Badan Penanggulangan Bencana Daerah",
    "Inspektorat": "Inspektorat Daerah",
    "Badan Perencanaan Pembangunan, Penelitian dan Pengembangan Daerah":
        "Badan Perencanaan Pembangunan, Riset dan Inovasi Daerah",
    "Bagian Perekonomian": "Bagian Perekonomian, SDA dan Administrasi Pembangunan",
    "Bagian Administrasi Pembangunan": "Bagian Perekonomian, SDA dan Administrasi Pembangunan",
    "Bagian Umum": "Bagian Umum dan Protokol",
    "Kecamatan Gondang Wetan": "Kecamatan Gondangwetan",
}


def _opd(s: Session, klien_id: int, nama: str) -> Opd | None:
    return s.query(Opd).filter(Opd.klien_id == klien_id, Opd.nama == nama).first()


def _gabung(s: Session, lama: Opd, baru: Opd) -> None:
    """Pindahkan akun & situs dari baris lama ke baris baru, lalu nonaktifkan lama."""
    for a in s.query(AkunSosmed).filter(AkunSosmed.opd_id == lama.id).all():
        ada = s.query(AkunSosmed).filter_by(
            klien_id=a.klien_id, platform=a.platform, username=a.username
        ).first()
        if ada is not None and ada.id != a.id:
            a.aktif = False
        else:
            a.opd_id = baru.id
    for st in s.query(OpdSitus).filter(OpdSitus.opd_id == lama.id).all():
        bentrok = s.query(OpdSitus).filter_by(opd_id=baru.id, url=st.url).first()
        if bentrok is None:
            st.opd_id = baru.id
        else:
            st.aktif = False
    lama.aktif = False


def selaraskan(s: Session, klien_id: int, daftar: list[dict]) -> dict[str, int]:
    """Terapkan daftar OPD 2026. Kembalikan ringkasan perubahan."""
    now = now_utc()
    ringkas = {"ganti_nama": 0, "dilebur": 0, "nonaktif": 0, "akun_baru": 0, "akun_nonaktif": 0}

    # 1) ganti nama / lebur
    for lama_nama, baru_nama in PETA_NAMA_2026.items():
        lama, baru = _opd(s, klien_id, lama_nama), _opd(s, klien_id, baru_nama)
        if lama is None:
            continue
        if baru is None:
            lama.nama = baru_nama
            ringkas["ganti_nama"] += 1
        else:
            _gabung(s, lama, baru)
            ringkas["dilebur"] += 1
    s.flush()

    nama_sah = {o["nama"] for o in daftar}

    # 2) perbarui atribut OPD yang sah
    for o in daftar:
        baris = _opd(s, klien_id, o["nama"])
        if baris is None:
            continue
        baris.jenis = o.get("jenis") or baris.jenis
        baris.situs = (o.get("situs") or "").strip()
        baris.aktif = True
        baris.sumber = "daftar Website OPD 2026"

    # 3) akun sosmed mengikuti daftar
    for o in daftar:
        baris = _opd(s, klien_id, o["nama"])
        if baris is None:
            continue
        sah_per_platform: dict[str, set[str]] = {}
        for item in (o.get("akun_daftar") or []):
            urai = urai_alamat((item.get("url") or "").strip())
            if not urai:
                continue
            platform, username, url = urai
            uname = normal_username(platform, username)
            sah_per_platform.setdefault(platform, set()).add(uname.lower())
            akun = s.query(AkunSosmed).filter_by(
                klien_id=klien_id, platform=platform, username=uname
            ).first()
            if akun is None:
                s.add(AkunSosmed(klien_id=klien_id, opd_id=baris.id, platform=platform,
                                 username=uname, url=url, aktif=True,
                                 asal="daftar OPD 2026", dibuat_oleh="sistem",
                                 dibuat=now, pengikut_daftar=item.get("pengikut")))
                ringkas["akun_baru"] += 1
            else:
                akun.opd_id = baris.id
                akun.url = url
                akun.aktif = True
                akun.asal = "daftar OPD 2026"
                akun.pengikut_daftar = item.get("pengikut")
        # akun platform sama yang tidak ada di daftar: nonaktif hanya bila belum punya konten
        for platform, sah in sah_per_platform.items():
            lain = s.query(AkunSosmed).filter(
                AkunSosmed.klien_id == klien_id,
                AkunSosmed.opd_id == baris.id,
                AkunSosmed.platform == platform,
                AkunSosmed.aktif.is_(True),
            ).all()
            for a in lain:
                if a.username.lower() in sah:
                    continue
                punya_konten = s.query(KontenSosmed.id).filter(
                    KontenSosmed.akun_id == a.id
                ).first()
                if punya_konten is None:
                    a.aktif = False
                    ringkas["akun_nonaktif"] += 1

    # 4) OPD di luar daftar tanpa akun aktif → nonaktif (riwayat tetap)
    for baris in s.query(Opd).filter(Opd.klien_id == klien_id, Opd.aktif.is_(True)).all():
        if baris.nama in nama_sah:
            continue
        punya_akun = s.query(AkunSosmed.id).filter(
            AkunSosmed.opd_id == baris.id, AkunSosmed.aktif.is_(True)
        ).first()
        if punya_akun is None:
            baris.aktif = False
            ringkas["nonaktif"] += 1

    return ringkas
