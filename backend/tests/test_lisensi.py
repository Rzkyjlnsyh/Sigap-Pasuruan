"""Kontrak /api/v1/lisensi: chip Shell butuh tanggal MULAI dan SAMPAI (lengkap dgn tahun)."""


def test_lisensi_punya_mulai_dan_sampai(auth):
    r = auth.get("/api/v1/lisensi")
    assert r.status_code == 200, r.text
    d = r.json()
    for k in ("klien", "mulai", "sampai", "aktif"):
        assert k in d, f"field {k} hilang: {d}"
    # ISO YYYY-MM-DD -> fmtTanggal() hanya bisa cetak tahun kalau panjangnya >= 10
    assert len(d["sampai"]) >= 10 and d["sampai"][:4].isdigit(), d["sampai"]
    assert d["mulai"] is None or len(d["mulai"]) >= 10, d["mulai"]
