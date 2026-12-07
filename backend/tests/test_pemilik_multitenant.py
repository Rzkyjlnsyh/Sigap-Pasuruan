"""Tes multi-tenant, Konsol Pemilik (agent.wonten.tech), pemisahan RBAC, & moderasi anti-spam."""
from __future__ import annotations

from app.core.security import hash_sandi
from app.db import now_utc, session
from app.models import Klien, Pengguna
from app.services.pipeline.crawler import kata_kunci_aktif


def _buat_pemilik() -> None:
    s = session()
    try:
        k = s.query(Klien).first()
        if not s.query(Pengguna).filter_by(nama_pengguna="pemilik_uji").first():
            s.add(Pengguna(
                klien_id=k.id,
                nama_pengguna="pemilik_uji",
                nama_tampil="Pemilik Mesin",
                peran="pemilik",
                sandi_hash=hash_sandi("PemilikUji!2026"),
                aktif=True,
                dibuat=now_utc(),
            ))
            s.commit()
    finally:
        s.close()


def _masuk(client, username: str, password: str, host: str | None = None):
    hdr = {"X-Sigap-CSRF": "1"}
    if host:
        hdr["Host"] = host
    return client.post("/api/v1/auth/masuk", json={"username": username, "password": password}, headers=hdr)


def test_klien_ditolak_di_endpoint_pemilik(client):
    assert _masuk(client, "admin", "SandiKuat12345").status_code == 200
    r = client.get("/api/v1/pemilik/ringkasan")
    assert r.status_code == 403
    r2 = client.get("/api/v1/pemilik/klien")
    assert r2.status_code == 403


def test_pemisahan_host_konsol(client, monkeypatch):
    from app.config import get_settings

    _buat_pemilik()
    st = get_settings()
    monkeypatch.setattr(st, "console_hosts", ["agent.wonten.tech"])

    # Admin klien ditolak masuk di host konsol
    r_klien_konsol = _masuk(client, "admin", "SandiKuat12345", host="agent.wonten.tech")
    assert r_klien_konsol.status_code == 403

    # Admin klien masuk di host klien, tapi ditolak saat mencoba mengakses pengaturan AI/mesin
    assert _masuk(client, "admin", "SandiKuat12345", host="sigap.wonten.tech").status_code == 200
    assert client.get("/api/v1/admin/ai", headers={"Host": "sigap.wonten.tech"}).status_code == 403
    assert client.get("/api/v1/admin/kesehatan", headers={"Host": "sigap.wonten.tech"}).status_code == 403

    # Pemilik masuk di host konsol dan boleh mengakses AI & ringkasan pemilik
    assert _masuk(client, "pemilik_uji", "PemilikUji!2026", host="agent.wonten.tech").status_code == 200
    assert client.get("/api/v1/admin/ai", headers={"Host": "agent.wonten.tech"}).status_code == 200
    assert client.get("/api/v1/pemilik/ringkasan", headers={"Host": "agent.wonten.tech"}).status_code == 200
    # Pemilik ditolak jika memanggil endpoint pemilik lewat host klien
    assert client.get("/api/v1/pemilik/ringkasan", headers={"Host": "sigap.wonten.tech"}).status_code == 403


def test_multi_tenant_tambah_klien_dan_moderasi_antispam(client):
    _buat_pemilik()
    assert _masuk(client, "pemilik_uji", "PemilikUji!2026").status_code == 200

    # 1. Tambah klien baru + akun admin pertamanya
    r = client.post(
        "/api/v1/pemilik/klien",
        headers={"X-Sigap-CSRF": "1"},
        json={
            "kode": "pemkab-tulungagung",
            "nama": "Pemerintah Kabupaten Tulungagung",
            "domain": "tulungagung.wonten.tech",
            "kuota_kata_kunci": 15,
            "kuota_sumber": 10,
            "kuota_situs_opd": 50,
            "admin_username": "admin_ta",
            "admin_nama": "Admin Tulungagung",
            "admin_sandi": "Tulungagung!2026",
        },
    )
    assert r.status_code == 200, r.text
    klien_baru_id = r.json()["item"]["id"]

    # 2. Login sebagai admin klien baru → submit kata kunci (termasuk kata terlalu umum/spam)
    assert _masuk(client, "admin_ta", "Tulungagung!2026").status_code == 200
    r_kk = client.post("/api/v1/kata-kunci", headers={"X-Sigap-CSRF": "1"}, json={"kata": "banjir tulungagung"})
    assert r_kk.status_code == 200
    r_spam = client.post("/api/v1/kata-kunci", headers={"X-Sigap-CSRF": "1"}, json={"kata": "berita harian"})
    assert r_spam.status_code == 200
    spam_id = [x["id"] for x in r_spam.json()["items"] if x["kata"] == "berita harian"][0]

    # Isolasi pengguna: admin_ta tidak boleh melihat pengguna milik klien lain atau peran pemilik
    r_usr = client.get("/api/v1/auth/pengguna")
    assert r_usr.status_code == 200
    usernames = {u["nama_pengguna"] for u in r_usr.json()["pengguna"]}
    assert "admin_ta" in usernames
    assert "pemilik_uji" not in usernames
    assert "pemilik" not in r_usr.json()["peran"]

    # 3. Login kembali sebagai pemilik → lihat pantauan lintas klien (paginated) & kecualikan spam
    assert _masuk(client, "pemilik_uji", "PemilikUji!2026").status_code == 200
    r_list = client.get(f"/api/v1/pemilik/pantauan?jenis=kata_kunci&klien_id={klien_baru_id}&halaman=1&per_halaman=10")
    assert r_list.status_code == 200
    assert r_list.json()["total"] == 2

    r_mod = client.post(
        f"/api/v1/pemilik/pantauan/kata_kunci/{spam_id}/moderasi",
        headers={"X-Sigap-CSRF": "1"},
        json={"dikecualikan": True, "catatan": "terlalu umum, berpotensi spam"},
    )
    assert r_mod.status_code == 200
    assert r_mod.json()["dikecualikan"] is True

    # Pastikan crawler hanya mengambil kata kunci yang TIDAK dikecualikan
    s = session()
    try:
        aktif = kata_kunci_aktif(s).get(klien_baru_id, [])
        assert "banjir tulungagung" in aktif
        assert "berita harian" not in aktif
    finally:
        s.close()

    # 4. Klien melihat status jujur "dikecualikan" pada daftar kata kuncinya
    assert _masuk(client, "admin_ta", "Tulungagung!2026").status_code == 200
    items_ta = client.get("/api/v1/kata-kunci").json()["items"]
    baris_spam = next(x for x in items_ta if x["id"] == spam_id)
    assert baris_spam["dikecualikan"] is True
    assert "spam" in baris_spam["catatan_moderasi"]
