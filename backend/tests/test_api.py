"""Tes integrasi API: auth, RBAC, CSRF, tenant, fitur inti."""
from __future__ import annotations


def test_healthz(client):
    r = client.get("/api/v1/healthz")
    assert r.status_code == 200


def test_login_salah(client):
    r = client.post("/api/v1/auth/masuk", json={"username": "admin", "password": "ngasal"})
    assert r.status_code == 401


def test_terlindungi_tanpa_sesi(client):
    assert client.get("/api/v1/ringkasan").status_code == 401
    assert client.get("/api/v1/berita").status_code == 401


def test_login_dan_sesi(auth):
    r = auth.get("/api/v1/auth/saya")
    assert r.status_code == 200
    assert r.json()["peran"] == "admin"


def test_csrf_ditolak(auth):
    auth.headers.pop("X-Sigap-CSRF", None)
    r = auth.post("/api/v1/kata-kunci", json={"kata": "uji csrf"})
    assert r.status_code == 403
    auth.headers["X-Sigap-CSRF"] = "1"


def test_ringkasan_dan_berita(auth, seed_artikel):
    rk = auth.get("/api/v1/ringkasan").json()
    assert rk["jumlah_total"] >= 3
    b = auth.get("/api/v1/berita", params={"sentimen": "negatif"}).json()
    assert b["total"] >= 2
    d = auth.get(f"/api/v1/berita/{seed_artikel[0]}")
    assert d.status_code == 200
    assert "Bangil" in d.json()["lokasi"]


def test_koreksi_label(auth, seed_artikel):
    r = auth.post("/api/v1/koreksi", json={"artikel_id": seed_artikel[2], "medan": "sentimen", "nilai": "netral"})
    assert r.status_code == 200
    ak = r.json()
    assert ak["sentimen"]["ditinjau"] >= 1
    # nilai tak sah ditolak
    r = auth.post("/api/v1/koreksi", json={"artikel_id": seed_artikel[2], "medan": "sentimen", "nilai": "aneh"})
    assert r.status_code == 400


def test_isu_dan_tindak_lanjut(auth, seed_artikel):
    items = auth.get("/api/v1/isu").json()["items"]
    assert any(i["topik"] == "Infrastruktur jalan & jembatan" for i in items)
    r = auth.post("/api/v1/isu", json={"topik": "Infrastruktur jalan & jembatan", "status": "ditugaskan",
                                       "opd_tujuan": "DPUPR", "catatan": "surat tugas terbit", "bukti_url": ""})
    assert r.status_code == 200
    t = next(i for i in r.json()["items"] if i["topik"] == "Infrastruktur jalan & jembatan")["tindak"]
    assert t["status"] == "ditugaskan"
    # tutup tanpa catatan → ditolak
    r = auth.post("/api/v1/isu", json={"topik": "Infrastruktur jalan & jembatan", "status": "selesai"})
    assert r.status_code == 400


def test_kata_kunci_kuota_dan_duplikat(auth):
    r = auth.post("/api/v1/kata-kunci", json={"kata": "purwosari"})
    assert r.status_code == 200
    r = auth.post("/api/v1/kata-kunci", json={"kata": "purwosari"})
    assert r.status_code == 409
    daftar = auth.get("/api/v1/kata-kunci").json()
    ada = [k for k in daftar["items"] if k["kata"] == "purwosari"]
    assert ada
    kid = ada[0]["id"]
    assert auth.delete(f"/api/v1/kata-kunci/{kid}").status_code == 200


def test_kata_kunci_tak_sah(auth):
    r = auth.post("/api/v1/kata-kunci", json={"kata": "a"})  # terlalu pendek
    assert r.status_code == 422
    r = auth.post("/api/v1/kata-kunci", json={"kata": "<script>alert(1)</script>"})
    assert r.status_code == 400


def test_peta_dan_wilayah(auth, seed_artikel):
    p = auth.get("/api/v1/peta").json()
    assert "Bangil" in p["per_kecamatan"]
    assert auth.get("/api/v1/peta/geojson").status_code == 200
    w = auth.get("/api/v1/wilayah").json()
    assert "Bangil" in w and len(w) == 24


def test_ekspor(auth, seed_artikel):
    csv = auth.get("/api/v1/ekspor", params={"format": "csv", "hari": 30})
    assert csv.status_code == 200
    assert csv.content.startswith(b"\xef\xbb\xbf")  # BOM UTF-8
    xlsx = auth.get("/api/v1/ekspor", params={"format": "xlsx"})
    assert xlsx.status_code == 200
    assert xlsx.content[:2] == b"PK"
    assert "attachment" in xlsx.headers["content-disposition"]


def test_admin_pengaturan_dan_audit(auth):
    r = auth.post("/api/v1/admin/pengaturan", json={"kunci": "skor_negatif", "nilai": "2"})
    assert r.status_code == 200
    audit = auth.get("/api/v1/admin/audit").json()["items"]
    assert any(a["aksi"] == "ubah_pengaturan" for a in audit)


def test_admin_kategori_regex_salah(auth):
    r = auth.post("/api/v1/admin/kategori", json={
        "topik": "Tes Rusak", "opd": "DPUPR", "sla_jam": 48, "pola": "(tidak ditutup", "aktif": False})
    assert r.status_code == 400  # regex tak sah ditolak — pipeline tak boleh rusak diam-diam


def test_rbac_operator_tidak_boleh_kelola(auth):
    """Buat pengguna operator → verifikasi hanya admin yang boleh mengubah kata kunci."""
    r = auth.post("/api/v1/auth/pengguna", json={
        "aksi": "tambah", "nama_pengguna": "operator.tes", "nama_tampil": "Operator Tes",
        "peran": "operator", "sandi": "SandiOperator1"})
    assert r.status_code == 200
    auth.post("/api/v1/auth/keluar")
    r = auth.post("/api/v1/auth/masuk", json={"username": "operator.tes", "password": "SandiOperator1"})
    assert r.status_code == 200
    auth.headers.update({"X-Sigap-CSRF": "1"})
    assert auth.get("/api/v1/ringkasan").status_code == 200          # boleh baca
    assert auth.get("/api/v1/admin/kesehatan").status_code == 403    # bukan admin
    r = auth.post("/api/v1/kata-kunci", json={"kata": "coba operator"})
    assert r.status_code == 403                                      # tidak boleh ubah
    auth.post("/api/v1/auth/keluar")
    auth.post("/api/v1/auth/masuk", json={"username": "admin", "password": "SandiKuat12345"})


def test_akurasi(auth, seed_artikel):
    ak = auth.get("/api/v1/akurasi").json()
    assert "sentimen" in ak and "target_sampel" in ak
