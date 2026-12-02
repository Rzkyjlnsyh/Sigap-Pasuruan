"""Migrasi data dari SQLite SIGAP versi lama (repo-original) ke skema baru.

Pemakaian:
    python -m app.migrate_old <jalur/db-lama.db> [--target jalur/db-baru.db]

Aturan migrasi (idempoten — aman dijalankan ulang):
  * Skema baru dibuat bila belum ada, lalu di-seed nilai dasarnya.
  * Baris yang sudah ada di target (cocok kunci unik) TIDAK diduplikasi.
  * Waktu ISO ber-offset WIB milik skema lama dikonversi ke naive-UTC.
  * kode_kategori lama dipetakan ulang ke id kategori baru lewat teks topik.
  * sandi_hash pengguna lama dibawa apa adanya — format PBKDF2 kompatibel.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from collections.abc import Iterator
from contextlib import contextmanager

from app.core.security import cek_sandi  # noqa: F401  (dipakai uji pascamigrasi)
from app.db import get_db, parse_iso
from app.models import (
    AiUsage,
    AkunSosmed,
    Artikel,
    ArtikelKlien,
    AuditLog,
    Base,
    IsuRiwayat,
    IsuTindak,
    Kategori,
    Klien,
    KomentarSosmed,
    KontenSosmed,
    Koreksi,
    Mention,
    Opd,
    Pengaturan,
    Pengguna,
    Peringatan,
    SosmedPosting,
    SosmedSnapshot,
    Sumber,
    SyncRun,
)

TARGET_LAMA_BERISI = ("artikel", "mentions", "koreksi", "isu_tindak", "isu_riwayat",
                      "peringatan", "konten_sosmed", "komentar_sosmed", "ai_usage", "sync_runs")


def _tabel_ada(lama: sqlite3.Connection, nama: str) -> bool:
    return lama.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nama,)
    ).fetchone() is not None


def _log_kosong(s, model) -> bool:
    """Tabel log/riwayat tanpa kunci unik: hanya dimigrasi sekali (bila target masih kosong)."""
    return s.query(model).count() == 0


def _baris(lama: sqlite3.Connection, nama: str) -> Iterator[sqlite3.Row]:
    if not _tabel_ada(lama, nama):
        return
    yield from lama.execute(f"SELECT * FROM {nama}")


@contextmanager
def _target(target_url: str | None):
    """Siapkan DB target: buat skema + seed bila kosong; kembalikan sesi SQLAlchemy."""
    from app.db import Database, session
    from app.seed.seed import jalankan as seed

    if target_url:
        import app.db as _dbmod

        _dbmod._db = Database(target_url)   # paksa DB tujuan khusus (di luar SIGAP_DATABASE_URL)
    db = get_db()
    Base.metadata.create_all(db.engine)
    s = session()
    seed(s)
    try:
        yield s
    finally:
        s.close()
        if target_url:
            import app.db as _dbmod

            _dbmod._db = None   # pulihkan agar proses lanjutan tak salah arah


def migrasi(jalan_lama: str, target_url: str | None = None) -> dict[str, int]:
    """Jalankan migrasi penuh; kembalikan jumlah baris baru per tabel."""
    lama = sqlite3.connect(f"file:{jalan_lama}?mode=ro", uri=True)
    lama.row_factory = sqlite3.Row
    hasil: dict[str, int] = {}
    with _target(target_url) as s:
        now_ids = {r.id: r.topik for r in s.query(Kategori).all()}
        topik_ke_id = {t: i for i, t in now_ids.items()}

        # ---- klien (kunci: kode)
        peta_klien: dict[int, int] = {}
        for r in _baris(lama, "klien"):
            k = s.query(Klien).filter_by(kode=r["kode"]).first()
            if k is None:
                k = Klien(kode=r["kode"], nama=r["nama"], api_kunci_hash=r["api_kunci_hash"],
                          aktif=bool(r["aktif"]), kuota_kata_kunci=r["kuota_kata_kunci"],
                          kuota_akun=r["kuota_akun"])
                s.add(k)
                s.flush()
                hasil["klien"] = hasil.get("klien", 0) + 1
            peta_klien[r["id"]] = k.id

        # ---- pengguna (sandi lama dibawa apa adanya — kompatibel)
        for r in _baris(lama, "pengguna"):
            if s.query(Pengguna).filter_by(nama_pengguna=r["nama_pengguna"]).first():
                continue
            kid = peta_klien.get(r["klien_id"]) if "klien_id" in r.keys() else None
            s.add(Pengguna(
                klien_id=kid or next(iter(peta_klien.values())),
                nama_pengguna=r["nama_pengguna"], nama_tampil=r["nama_tampil"] or r["nama_pengguna"],
                peran=r["peran"] if r["peran"] in ("admin", "analis", "operator", "pimpinan", "opd") else "analis",
                sandi_hash=r["sandi_hash"], aktif=bool(r["aktif"]),
            ))
            hasil["pengguna"] = hasil.get("pengguna", 0) + 1

        # ---- pengaturan (nilai lama menimpa bila kunci dikenal)
        for r in _baris(lama, "pengaturan"):
            p = s.get(Pengaturan, r["kunci"])
            if p is not None and p.nilai != r["nilai"]:
                p.nilai = str(r["nilai"])[:200]
                hasil["pengaturan"] = hasil.get("pengaturan", 0) + 1

        # ---- sumber (merge per nama)
        for r in _baris(lama, "sumber"):
            if s.query(Sumber).filter_by(nama=r["nama"]).first():
                continue
            s.add(Sumber(jenis=r["jenis"], nama=r["nama"], url=r["url"], aktif=bool(r["aktif"]),
                         interval_jam=r["interval_jam"] or 12,
                         terakhir_sync=parse_iso(r["terakhir_sync"]),
                         jumlah_terakhir=r["jumlah_terakhir"] or 0, catatan="migrasi dari v1"))
            hasil["sumber"] = hasil.get("sumber", 0) + 1

        # ---- opd (merge per klien+nama) → peta id lama→baru
        peta_opd: dict[int, int] = {}
        for r in _baris(lama, "opd"):
            kid = peta_klien.get(r["klien_id"])
            if kid is None:
                continue
            o = s.query(Opd).filter_by(klien_id=kid, nama=r["nama"]).first()
            if o is None:
                o = Opd(klien_id=kid, nama=r["nama"], jenis=r["jenis"] or "Lainnya",
                        situs=r["situs"] or "", aktif=bool(r["aktif"]), sumber="migrasi dari v1")
                s.add(o)
                s.flush()
                hasil["opd"] = hasil.get("opd", 0) + 1
            peta_opd[r["id"]] = o.id

        # ---- akun_sosmed (merge per klien+platform+username) → peta id
        peta_akun: dict[int, int] = {}
        for r in _baris(lama, "akun_sosmed"):
            kid = peta_klien.get(r["klien_id"])
            if kid is None:
                continue
            a = s.query(AkunSosmed).filter_by(klien_id=kid, platform=r["platform"],
                                              username=r["username"]).first()
            if a is None:
                a = AkunSosmed(klien_id=kid, platform=r["platform"], username=r["username"],
                               url=r["url"] or "", aktif=bool(r["aktif"]), asal="migrasi dari v1",
                               external_id=r["external_id"],
                               status_terakhir=r["status_terakhir"], pesan_terakhir=r["pesan_terakhir"],
                               terakhir_sync=parse_iso(r["terakhir_sync"]))
                s.add(a)
                s.flush()
                hasil["akun_sosmed"] = hasil.get("akun_sosmed", 0) + 1
            if a.opd_id is None and r["opd_id"] in peta_opd:
                a.opd_id = peta_opd[r["opd_id"]]
            peta_akun[r["id"]] = a.id

        # ---- artikel → mentions (artikel lama unik per tautan/hash)
        peta_artikel: dict[int, int] = {}
        for r in _baris(lama, "artikel"):
            ada = None
            if r["tautan"]:
                ada = s.query(Artikel).filter_by(tautan=r["tautan"]).first()
            if ada is None:
                ada = s.query(Artikel).filter_by(hash_isi=r["hash_isi"]).first()
            if ada is None:
                ada = Artikel(tautan=r["tautan"], judul=r["judul"], ringkas=r["ringkas"] or "",
                              media=r["media"] or "", feed=r["feed"] or "",
                              terbit=parse_iso(r["terbit"]), tanggal=r["tanggal"],
                              kategori_asli=r["kategori_asli"] or "", hash_isi=r["hash_isi"])
                s.add(ada)
                s.flush()
                hasil["artikel"] = hasil.get("artikel", 0) + 1
            peta_artikel[r["id"]] = ada.id

        if _tabel_ada(lama, "mentions"):
            for r in _baris(lama, "mentions"):
                aid_baru = peta_artikel.get(r["artikel_id"])
                if aid_baru is None or s.query(Mention).filter_by(artikel_id=aid_baru).first():
                    continue
                kid_baru = topik_ke_id.get(r["topik"]) if r["topik"] else None
                s.add(Mention(
                    artikel_id=aid_baru, topik=r["topik"] or "Lain-lain / belum terklasifikasi",
                    opd=r["opd"] or "Lintas OPD", kode_kategori=kid_baru,
                    sentimen=r["sentimen"] or "netral", sentimen_leksikon=r["sentimen_leksikon"] or "netral",
                    skor_leksikon=r["skor_leksikon"] or 0.0, keyakinan=r["keyakinan"] if r["keyakinan"] is not None else 0.4,
                    intensitas=r["intensitas"], urgensi=r["urgensi"], potensi_krisis=bool(r["potensi_krisis"]),
                    target=r["target"], lokasi=r["lokasi"] or "", presisi=r["presisi"] or "T4",
                    lokasi_bukti=r["lokasi_bukti"] or "", lokasi_llm=r["lokasi_llm"], presisi_llm=r["presisi_llm"],
                    topik_llm=r["topik_llm"], opd_llm=r["opd_llm"],
                    wilayah_jenis=r["wilayah_jenis"] or "Tidak disebut",
                    fokus=r["fokus"] or "Umum & wilayah",
                    ringkas_ai=r["ringkas_ai"], alasan_ai=r["alasan_ai"],
                    model=r["model"], prompt_versi=r["prompt_versi"],
                    diubah_oleh=r["diubah_oleh"], diperbarui=parse_iso(r["diperbarui"]),
                ))
                hasil["mentions"] = hasil.get("mentions", 0) + 1

        # ---- artikel_klien
        for r in _baris(lama, "artikel_klien"):
            kid = peta_klien.get(r["klien_id"])
            aid = peta_artikel.get(r["artikel_id"])
            if kid is None or aid is None:
                continue
            if s.query(ArtikelKlien).filter_by(artikel_id=aid, klien_id=kid).first() is None:
                s.add(ArtikelKlien(artikel_id=aid, klien_id=kid, kata_kunci=r["kata_kunci"] or ""))
                hasil["artikel_klien"] = hasil.get("artikel_klien", 0) + 1

        # ---- koreksi
        for r in _baris(lama, "koreksi"):
            kid = peta_klien.get(r["klien_id"])
            aid = peta_artikel.get(r["artikel_id"])
            if kid is None or aid is None:
                continue
            if s.query(Koreksi).filter_by(klien_id=kid, artikel_id=aid, medan=r["medan"]).first() is None:
                s.add(Koreksi(klien_id=kid, artikel_id=aid, medan=r["medan"],
                              nilai_mesin=r["nilai_mesin"] or "", sumber_mesin=r["sumber_mesin"] or "leksikon",
                              nilai_baru=r["nilai_baru"], oleh=r["oleh"] or "", waktu=parse_iso(r["waktu"])))
                hasil["koreksi"] = hasil.get("koreksi", 0) + 1

        # ---- isu_tindak + riwayat
        peta_isu: dict[int, int] = {}
        for r in _baris(lama, "isu_tindak"):
            kid = peta_klien.get(r["klien_id"])
            if kid is None:
                continue
            t = s.query(IsuTindak).filter_by(klien_id=kid, topik=r["topik"]).first()
            if t is None:
                t = IsuTindak(klien_id=kid, topik=r["topik"], status=r["status"] or "baru",
                              opd_tujuan=r["opd_tujuan"], catatan=r["catatan"], bukti_url=r["bukti_url"],
                              diubah_oleh=r["diubah_oleh"], diubah=parse_iso(r["diubah"]))
                s.add(t)
                s.flush()
                hasil["isu_tindak"] = hasil.get("isu_tindak", 0) + 1
            peta_isu[r["id"]] = t.id
        if _log_kosong(s, IsuRiwayat):
          for r in _baris(lama, "isu_riwayat"):
            iid = peta_isu.get(r["isu_id"])
            if iid is None:
                continue
            s.add(IsuRiwayat(isu_id=iid, waktu=parse_iso(r["waktu"]), oleh=r["oleh"] or "",
                             status_lama=r["status_lama"], status_baru=r["status_baru"] or "baru",
                             opd_tujuan=r["opd_tujuan"], catatan=r["catatan"], bukti_url=r["bukti_url"]))
            hasil["isu_riwayat"] = hasil.get("isu_riwayat", 0) + 1

        # ---- peringatan (kunci_unik unik)
        for r in _baris(lama, "peringatan"):
            if s.query(Peringatan).filter_by(kunci_unik=r["kunci_unik"]).first():
                continue
            s.add(Peringatan(klien_id=peta_klien.get(r["klien_id"]), jenis=r["jenis"], tingkat=r["tingkat"],
                             judul=r["judul"], isi=r["isi"] or "", tautan=r["tautan"] or "",
                             kunci_unik=r["kunci_unik"], dibuat=parse_iso(r["dibuat"]),
                             terkirim=parse_iso(r["terkirim"]), status_kirim=r["status_kirim"],
                             dibaca_oleh=r["dibaca_oleh"], dibaca=parse_iso(r["dibaca"])))
            hasil["peringatan"] = hasil.get("peringatan", 0) + 1

        # ---- konten & komentar sosmed
        for r in _baris(lama, "konten_sosmed"):
            kid = peta_klien.get(r["klien_id"])
            if kid is None:
                continue
            if s.query(KontenSosmed).filter_by(
                klien_id=kid, platform=r["platform"], external_id=r["external_id"]
            ).first():
                continue
            s.add(KontenSosmed(
                klien_id=kid, platform=r["platform"], external_id=r["external_id"], url=r["url"],
                akun=r["akun"], nama_tampil=r["nama_tampil"], jenis_akun=r["jenis_akun"],
                akun_id=peta_akun.get(r["akun_id"]), opd_id=peta_opd.get(r["opd_id"]),
                waktu=parse_iso(r["waktu"]), tanggal=r["tanggal"],
                jenis_konten=r["jenis_konten"], teks=r["teks"] or "", tagar=r["tagar"],
                suka=r["suka"], komentar=r["komentar"], bagikan=r["bagikan"], simpan=r["simpan"],
                tayang=r["tayang"], url_gambar=r["url_gambar"], lokasi_tag=r["lokasi_tag"],
                sumber=r["sumber"], diambil_pada=parse_iso(r["diambil_pada"]),
                sentimen=r["sentimen"], skor=r["skor"], topik=r["topik"], opd_label=r["opd_label"],
                lokasi=r["lokasi"], presisi=r["presisi"],
            ))
            hasil["konten_sosmed"] = hasil.get("konten_sosmed", 0) + 1
        for r in _baris(lama, "komentar_sosmed"):
            kid = peta_klien.get(r["klien_id"])
            if kid is None:
                continue
            if s.query(KomentarSosmed).filter_by(
                klien_id=kid, platform=r["platform"], external_id=r["external_id"]
            ).first():
                continue
            s.add(KomentarSosmed(
                klien_id=kid, platform=r["platform"], external_id=r["external_id"],
                id_posting=r["id_posting"] or "", waktu=parse_iso(r["waktu"]), teks=r["teks"] or "",
                suka=r["suka"], dibalas_akun=r["dibalas_akun"], diambil_pada=parse_iso(r["diambil_pada"]),
                sentimen=r["sentimen"], skor=r["skor"], topik=r["topik"]))
            hasil["komentar_sosmed"] = hasil.get("komentar_sosmed", 0) + 1

        # ---- snapshot & posting sosmed
        if _log_kosong(s, SosmedSnapshot):
          for r in _baris(lama, "sosmed_snapshot"):
            aid = peta_akun.get(r["akun_id"])
            if aid is None:
                continue
            s.add(SosmedSnapshot(akun_id=aid, waktu=parse_iso(r["waktu"]), status=r["status"] or "ok",
                                 pengikut=r["pengikut"], jumlah_posting=r["jumlah_posting"],
                                 pesan=r["pesan"] or "migrasi dari v1"))
            hasil["sosmed_snapshot"] = hasil.get("sosmed_snapshot", 0) + 1
        for r in _baris(lama, "sosmed_posting"):
            aid = peta_akun.get(r["akun_id"])
            if aid is None or s.get(SosmedPosting, (aid, r["external_id"])):
                continue
            s.add(SosmedPosting(akun_id=aid, external_id=r["external_id"],
                                waktu=parse_iso(r["waktu"]) or parse_iso("2020-01-01T00:00:00+07:00"),
                                judul=r["judul"] or "", tautan=r["tautan"] or "",
                                suka=r["suka"], komentar=r["komentar"], ditonton=r["ditonton"]))
            hasil["sosmed_posting"] = hasil.get("sosmed_posting", 0) + 1

        # ---- ai_usage / sync_runs / audit
        if _log_kosong(s, AiUsage):
          for r in _baris(lama, "ai_usage"):
            s.add(AiUsage(waktu=parse_iso(r["waktu"]), tugas=r["tugas"], model=r["model"],
                          jumlah_item=r["jumlah_item"] or 0, token_masuk=r["token_masuk"] or 0,
                          token_keluar=r["token_keluar"] or 0, biaya_idr=r["biaya_idr"] or 0.0,
                          dipakai_oleh=r["dipakai_oleh"] or "migrasi", status=r["status"] or "sukses",
                          pesan=r["pesan"]))
            hasil["ai_usage"] = hasil.get("ai_usage", 0) + 1
        if _log_kosong(s, SyncRun):
          for r in _baris(lama, "sync_runs"):
            s.add(SyncRun(mulai=parse_iso(r["mulai"]), selesai=parse_iso(r["selesai"]),
                          sumber=r["sumber"] or "migrasi", jumlah_masuk=r["jumlah_masuk"] or 0,
                          jumlah_diterima=r["jumlah_diterima"] or 0, jumlah_gagal=r["jumlah_gagal"] or 0,
                          status=r["status"] or "sukses", pesan="migrasi: " + (r["pesan"] or "")[:1200]))
            hasil["sync_runs"] = hasil.get("sync_runs", 0) + 1
        if _log_kosong(s, AuditLog):
          for r in _baris(lama, "audit_logs"):
            s.add(AuditLog(waktu=parse_iso(r["waktu"]), aktor=r["aktor"] or "migrasi", aksi=r["aksi"],
                           entitas=r["entitas"] or "", nilai_lama=r["nilai_lama"], nilai_baru=r["nilai_baru"],
                           ip=r["ip"] or ""))
            hasil["audit_logs"] = hasil.get("audit_logs", 0) + 1

        s.commit()

    lama.close()
    return hasil


def main() -> None:
    ap = argparse.ArgumentParser(description="Migrasi DB SIGAP v1 → v2")
    ap.add_argument("db_lama", help="jalur berkas SQLite versi lama")
    ap.add_argument("--target", default=None, help="URL database tujuan (bawaan: dari SIGAP_DATABASE_URL)")
    a = ap.parse_args()
    try:
        hasil = migrasi(a.db_lama, a.target)
    except sqlite3.Error as e:
        sys.exit(f"migrasi gagal: {e}")
    print("migrasi selesai — baris baru per tabel:")
    for tabel, n in sorted(hasil.items()):
        print(f"  {tabel:<18} {n}")


if __name__ == "__main__":
    main()
