"""Tes pantau website OPD: parser, status, dan integrasi jalur berita.

Tidak menyentuh jaringan: `_ambil` diganti fungsi palsu berisi HTML contoh.
"""
from __future__ import annotations

from datetime import timedelta

from app.db import now_utc, session
from app.models import Klien, Opd, OpdSitus, SitusPantau
from app.services import situs_opd
from app.services.pipeline import cleaner
from app.services.pipeline.crawler import ItemMentah

NAMA_OPD_UJI = "Kecamatan Contoh Uji Situs"
URL_UJI = "https://kecamatan-contoh.pasuruankab.go.id/"

HTML_DAFTAR = """
<html><head><title>Berita - Kecamatan Contoh</title></head><body>
<ul>
  <li><a href="/isiberita/perbaikan-jalan-poros-desa-sukamaju">Perbaikan jalan poros desa Sukamaju rampung</a>
      <span>12 November 2026</span></li>
  <li><a href="https://kecamatan-contoh.pasuruankab.go.id/isiberita/posyandu-balita-desa-sukamaju">Posyandu balita desa Sukamaju gelar imunisasi</a>
      <span>3 Desember 2026</span></li>
  <li><a href="/isiberita/x">Baca selengkapnya</a></li>
</ul></body></html>
"""

HTML_DISKOMINFO = """
<html><head><title>Dinas Komunikasi dan Informatika Kabupaten Pasuruan</title></head>
<body><h1>Beranda</h1></body></html>
"""


def _siapkan():
    """Buat OPD + website + baris pantau untuk satu tes (dibersihkan di akhir)."""
    s = session()
    klien = s.query(Klien).first()
    ids = [x.id for x in s.query(OpdSitus).filter(OpdSitus.url == URL_UJI).all()]
    if ids:
        s.query(SitusPantau).filter(SitusPantau.opd_situs_id.in_(ids)).delete(synchronize_session=False)
        s.query(OpdSitus).filter(OpdSitus.id.in_(ids)).delete(synchronize_session=False)
    s.query(Opd).filter(Opd.klien_id == klien.id, Opd.nama == NAMA_OPD_UJI).delete()
    s.commit()
    opd = Opd(klien_id=klien.id, nama=NAMA_OPD_UJI, jenis="Kecamatan",
              situs=URL_UJI, aktif=True, sumber="uji", dibuat=now_utc())
    s.add(opd)
    s.flush()
    situs = OpdSitus(opd_id=opd.id, nama="Portal Resmi", url=URL_UJI, jenis="utama",
                     aktif=True, dibuat=now_utc())
    s.add(situs)
    s.flush()
    pantau = SitusPantau(opd_situs_id=situs.id, status="belum_dicek",
                         dibuat=now_utc(), diubah=now_utc())
    s.add(pantau)
    s.commit()
    return s, klien, situs, pantau, opd


def _bersihkan():
    s = session()
    ids = [x.id for x in s.query(OpdSitus).filter(OpdSitus.url == URL_UJI).all()]
    if ids:
        s.query(SitusPantau).filter(SitusPantau.opd_situs_id.in_(ids)).delete(synchronize_session=False)
        s.query(OpdSitus).filter(OpdSitus.id.in_(ids)).delete(synchronize_session=False)
    s.query(Opd).filter(Opd.nama == NAMA_OPD_UJI).delete()
    s.commit()
    s.close()


def test_urai_daftar_menemukan_judul_dan_tanggal():
    item = situs_opd.urai_daftar(HTML_DAFTAR, "https://kecamatan-contoh.pasuruankab.go.id/berita")
    assert len(item) == 2
    tanggal = {i["judul"]: i["tanggal"] for i in item}
    assert tanggal["Perbaikan jalan poros desa Sukamaju rampung"] == "2026-11-12"
    assert tanggal["Posyandu balita desa Sukamaju gelar imunisasi"] == "2026-12-03"
    assert all(i["tautan"].startswith("https://") for i in item)


def test_baca_situs_aktif(monkeypatch):
    monkeypatch.setattr(situs_opd, "_ambil", lambda url: (200, HTML_DAFTAR, True))
    hasil = situs_opd.baca_situs(URL_UJI, "Kecamatan Contoh")
    assert hasil.status == "aktif"
    assert hasil.http == 200 and hasil.tls_sah is True
    assert len(hasil.item) == 2


def test_baca_situs_dialihkan_ke_diskominfo(monkeypatch):
    monkeypatch.setattr(situs_opd, "_ambil", lambda url: (200, HTML_DISKOMINFO, True))
    hasil = situs_opd.baca_situs(URL_UJI, "Dinas Contoh")
    assert hasil.status == "dialihkan"
    assert "Diskominfo" in hasil.pesan


def test_baca_situs_galat_http(monkeypatch):
    monkeypatch.setattr(situs_opd, "_ambil", lambda url: (503, "", True))
    hasil = situs_opd.baca_situs(URL_UJI, "Dinas Contoh")
    assert hasil.status == "galat" and hasil.http == 503


def test_baca_situs_tidak_terjangkau(monkeypatch):
    def gagal(url):
        raise OSError("connection reset")

    monkeypatch.setattr(situs_opd, "_ambil", gagal)
    hasil = situs_opd.baca_situs(URL_UJI, "Dinas Contoh")
    assert hasil.status == "tidak_terjangkau" and hasil.tls_sah is None


def test_panen_menyimpan_status_dan_menghasilkan_item(client, monkeypatch):
    s, _klien, _situs, pantau, opd = _siapkan()
    try:
        monkeypatch.setattr(situs_opd, "_ambil", lambda url: (200, HTML_DAFTAR, True))
        monkeypatch.setattr(situs_opd.time, "sleep", lambda *_: None)
        item, ringkas = situs_opd.panen(s, paksa=True, amb={"situs_jeda_detik": 0, "situs_maks_per_siklus": 100})
        s.refresh(pantau)
        assert pantau.status == "aktif"
        assert pantau.jumlah_terbaca >= 2
        assert "Website OPD" in ringkas
        milik = [i for i in item if i.sumber_asli == opd.nama]
        assert milik and all(i.wajib and i.feed == situs_opd.PREFIX_FEED + opd.nama for i in milik)
    finally:
        _bersihkan()


def test_panen_menghormati_interval(client, monkeypatch):
    s, _klien, _situs, pantau, _opd = _siapkan()
    try:
        pantau.terakhir_cek = now_utc() - timedelta(minutes=5)
        pantau.status = "aktif"
        s.commit()
        dipanggil: list[str] = []
        monkeypatch.setattr(situs_opd, "_ambil",
                            lambda url: dipanggil.append(url) or (200, HTML_DAFTAR, True))
        item, _ = situs_opd.panen(s, paksa=False,
                                  amb={"situs_interval_jam": 11, "situs_jeda_detik": 0,
                                       "situs_maks_per_siklus": 100})
        assert item == []
        assert dipanggil == []      # belum jatuh tempo → tidak dihubungi
    finally:
        _bersihkan()


def test_terbitan_situs_opd_lolos_saring_kata_kunci():
    """Berita website OPD sendiri tetap masuk walau tanpa kata 'pasuruan'."""
    judul = "Perbaikan jalan poros desa Sukamaju rampung"
    tautan = "https://kecamatan-contoh.pasuruankab.go.id/isiberita/a"
    amb = {"skor_negatif": 2, "skor_positif": -1}
    wajib = ItemMentah(judul=judul, tautan=tautan, terbit="2026-11-12",
                       sumber_asli="Kecamatan Contoh",
                       feed=situs_opd.PREFIX_FEED + "Kecamatan Contoh", wajib=True)
    hasil = cleaner.bersihkan([wajib], kategori=[], amb=amb, kata_kunci={1: ["pasuruan"]})
    assert len(hasil) == 1 and hasil[0]["judul"].startswith("Perbaikan jalan")

    biasa = ItemMentah(judul=judul, tautan=tautan, terbit="2026-11-12",
                       sumber_asli="Kecamatan Contoh", feed="lain")
    assert cleaner.bersihkan([biasa], kategori=[], amb=amb, kata_kunci={1: ["pasuruan"]}) == []


def test_daftar_ringkasan(client):
    s, klien, _situs, pantau, _opd = _siapkan()
    try:
        pantau.status = "aktif"
        pantau.terakhir_cek = now_utc()
        s.commit()
        r = situs_opd.daftar(s, klien.id)
        baris = [b for b in r["situs"] if b["opd"] == NAMA_OPD_UJI]
        assert len(baris) == 1 and baris[0]["status"] == "aktif"
        assert r["jumlah_situs"] >= 1
    finally:
        _bersihkan()


def test_panen_dibatasi_per_siklus(client, monkeypatch):
    """Banyak situs dibatasi `situs_maks_per_siklus` agar satu siklus tidak menggantung."""
    s, _klien, _situs, _pantau, _opd = _siapkan()
    try:
        dipanggil: list[str] = []
        monkeypatch.setattr(situs_opd, "_ambil",
                            lambda url: dipanggil.append(url) or (200, HTML_DAFTAR, True))
        monkeypatch.setattr(situs_opd.time, "sleep", lambda *_: None)
        situs_opd.panen(s, paksa=True, amb={"situs_jeda_detik": 0, "situs_maks_per_siklus": 3})
        from urllib.parse import urlparse

        host = {urlparse(u).hostname for u in dipanggil}
        assert len(host) == 3, f"hanya 3 situs boleh dibaca, dapat {len(host)}"
    finally:
        _bersihkan()
