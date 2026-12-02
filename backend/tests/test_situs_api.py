"""Tes API pantau website OPD (panel Sumber)."""
from __future__ import annotations

from app.services import situs_opd


def test_daftar_situs_opd_dari_seed(auth):
    r = auth.get("/api/v1/admin/situs-opd")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["jumlah_situs"] >= 50, "seed OPD 2026 harus mengisi website resmi"
    contoh = data["situs"][0]
    for kunci in ("opd", "url", "status", "terakhir_cek", "berita_masuk"):
        assert kunci in contoh
    assert {"aktif", "bermasalah", "belum_dicek"} <= set(data)


def test_uji_situs_opd_memakai_pembaca(monkeypatch, auth):
    from app.services.situs_opd import HasilSitus

    monkeypatch.setattr(
        situs_opd, "baca_situs",
        lambda url, nama="": HasilSitus(status="aktif", http=200, tls_sah=True,
                                        item=[{"judul": "Contoh berita OPD", "tautan": url,
                                               "tanggal": "2026-12-01"}]),
    )
    daftar = auth.get("/api/v1/admin/situs-opd").json()
    sid = daftar["situs"][0]["situs_id"]
    r = auth.post(f"/api/v1/admin/situs-opd/{sid}/uji")
    assert r.status_code == 200, r.text
    hasil = r.json()
    assert hasil["status"] == "aktif" and hasil["jumlah"] == 1

    # status tersimpan: GET berikutnya menampilkan aktif
    lagi = auth.get("/api/v1/admin/situs-opd").json()
    baris = next(b for b in lagi["situs"] if b["situs_id"] == sid)
    assert baris["status"] == "aktif"


def test_ubah_situs_opd_nonaktif(auth):
    daftar = auth.get("/api/v1/admin/situs-opd").json()
    sid = daftar["situs"][-1]["situs_id"]
    r = auth.post(f"/api/v1/admin/situs-opd/{sid}", json={"aktif": False})
    assert r.status_code == 200 and r.json()["aktif"] is False
    auth.post(f"/api/v1/admin/situs-opd/{sid}", json={"aktif": True})


def test_uji_situs_opd_tidak_ada(auth):
    r = auth.post("/api/v1/admin/situs-opd/999999/uji")
    assert r.status_code == 404
