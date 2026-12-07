"""Tes konektor Muse Sheet (TikTok), YouTube publik, Meta enkripsi, tanggal WIB, & anti-duplikat."""
from __future__ import annotations

import pytest

from app.db import now_utc, session
from app.models import KataKunci, Klien, KontenSosmed, Pengaturan
from app.services import integrasi
from app.services.connectors.base import parse_angka_ringkas, parse_tanggal_wib, sanitasi_sel
from app.services.connectors.muse_sheet import impor_csv_teks, url_ekspor_csv


def test_whitelist_url_google_sheet():
    u = "https://docs.google.com/spreadsheets/d/1m2jg46Q9gj6IE9Zc_TEbJwo6aU0nh8pjBl66Z3fxvUI/edit?gid=1508274404#gid=1508274404"
    csv_u = url_ekspor_csv(u)
    assert csv_u == "https://docs.google.com/spreadsheets/d/1m2jg46Q9gj6IE9Zc_TEbJwo6aU0nh8pjBl66Z3fxvUI/export?format=csv&gid=1508274404"
    with pytest.raises(ValueError):
        url_ekspor_csv("http://127.0.0.1/spreadsheets/d/123456789012345")
    with pytest.raises(ValueError):
        url_ekspor_csv("https://evil.example.com/spreadsheets/d/123456789012345")


def test_parse_tanggal_wib_dan_sanitasi():
    dt1, tgl1 = parse_tanggal_wib("2026-10-22 21:54")
    assert dt1 is not None and tgl1 == "2026-10-22"
    dt2, tgl2 = parse_tanggal_wib("3 jam yang lalu")
    assert dt2 is not None and tgl2 is not None
    dt3, tgl3 = parse_tanggal_wib("2 days ago")
    assert dt3 is not None and tgl3 is not None
    assert sanitasi_sel("=CMD|' /C calc'!A0").startswith("'")
    assert parse_angka_ringkas("32,4 rb x ditonton") == 32400


def test_impor_muse_filter_tiktok_kata_kunci_dan_anti_duplikat(client):
    csv_data = (
        "diambil_pada,platform,akun,id_posting,url_posting,waktu_posting,jenis_konten,teks,tagar,suka,komentar,bagikan,simpan,tayang,url_gambar,lokasi,sumber\n"
        "2026-10-22 23:25,instagram,pemkabpasuruan,IG1,https://instagram.com/p/IG1,2026-10-22 15:54,reel,Banjir Pasuruan,,86,,,,,,,,akun\n"
        "2026-10-22 23:25,tiktok,wargapas,TT1,https://tiktok.com/@wargapas/video/TT1,2026-10-22 21:54,video,Hujan lebat banjir di Pandaan Pasuruan,#pasuruan,120,5,10,2,5000,,Pandaan,kata:pasuruan\n"
        "2026-10-22 23:25,tiktok,spammer,TT2,https://tiktok.com/@spammer/video/TT2,2026-10-22 21:54,video,Promo diskon sepatu murah banget,,10,0,0,0,100,,,kata:promo\n"
        "2026-10-22 23:25,tiktok,tanpatgl,TT3,https://tiktok.com/@tanpatgl/video/TT3,tanggal-rusak,video,Banjir Pasuruan lagi,,5,0,0,0,50,,,kata:pasuruan\n"
    )
    s = session()
    try:
        k = Klien(kode="uji-muse", nama="Klien Uji Muse", aktif=True, lembar_platform="tiktok", dibuat=now_utc())
        s.add(k)
        s.flush()
        s.add(KataKunci(klien_id=k.id, kata="pasuruan", aktif=True, dikecualikan=False, dibuat=now_utc()))
        s.add(KataKunci(klien_id=k.id, kata="promo", aktif=True, dikecualikan=True, catatan_moderasi="spam", dibuat=now_utc()))
        s.commit()

        h1 = impor_csv_teks(s, k, csv_data)
        s.commit()
        assert h1["lolos_platform"] == 3      # 3 baris tiktok (instagram diabaikan)
        assert h1["ditolak_tanggal"] == 1     # TT3 tanggal rusak ditolak
        assert h1["lolos_kata"] == 1          # hanya TT1 cocok ('promo' dikecualikan!)
        assert h1["baru"] == 1

        # Impor ulang dengan angka suka lebih besar -> anti-duplikat UPSERT (baru=0, diperbarui=1)
        h2 = impor_csv_teks(s, k, csv_data.replace(",120,", ",999,"))
        s.commit()
        assert h2["baru"] == 0 and h2["diperbarui"] == 1
        row = s.query(KontenSosmed).filter_by(klien_id=k.id, platform="tiktok", external_id="TT1").one()
        assert row.suka == 999
        assert row.tanggal == "2026-10-22"
        assert (row.akun or "").startswith("warga-")
    finally:
        s.close()


def test_enkripsi_token_meta(client):
    s = session()
    try:
        res = integrasi.simpan_meta(s, "17841400999", "v21.0", "EAAG-rahasia-meta-12345")
        assert res["siap"] is True
        assert res["token_samar"].endswith("2345")
        raw = s.get(Pengaturan, integrasi.META_TOKEN_KEY)
        assert raw is not None and "EAAG-rahasia" not in raw.nilai
        assert integrasi.meta_kredensial(s)["token"] == "EAAG-rahasia-meta-12345"
        integrasi.hapus_token_meta(s)
        assert integrasi.ringkasan_meta(s)["token_ada"] is False
    finally:
        s.close()


def test_parse_tanggal_wib_suffix_dan_ai_sosmed_tanpa_kunci(client):
    dt, tgl = parse_tanggal_wib("2026-11-05 10:38 WIB")
    assert dt is not None and tgl == "2026-11-05"
    from app.services.connectors import ai_sosmed
    s = session()
    try:
        res = ai_sosmed.nilai_konten_sosmed(s, klien_id=1)
        assert res["status"] in ("dilewati", "sukses", "batas_biaya")
    finally:
        s.close()
