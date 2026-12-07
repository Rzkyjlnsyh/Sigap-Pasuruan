"""Uji Manajer Jadwal (Cron), keamanan pengaturan, konfig crawler per-tenant, dan biaya AI per-tenant."""
from __future__ import annotations

import pytest

from app.core.security import hash_sandi
from app.db import now_utc, session
from app.models import AiUsage, Klien, Pengguna, Sumber
from app.services import integrasi
from app.services.settings import parse_spesifikasi_jadwal


def _login_pemilik(client):
    s = session()
    try:
        ada = s.query(Pengguna).filter_by(nama_pengguna="pemilik_test").first()
        if not ada:
            s.add(Pengguna(
                klien_id=1, nama_pengguna="pemilik_test", nama_tampil="Pemilik Uji",
                peran="pemilik", sandi_hash=hash_sandi("Pemilik-Uji-998877!"), aktif=True,
            ))
            s.commit()
    finally:
        s.close()
    r = client.post(
        "/api/v1/auth/masuk",
        json={"username": "pemilik_test", "password": "Pemilik-Uji-998877!"},
        headers={"X-Sigap-CSRF": "1"},
    )
    assert r.status_code == 200


def test_parse_spesifikasi_jadwal():
    assert parse_spesifikasi_jadwal("06:00,17:00")["mode"] == "harian"
    assert parse_spesifikasi_jadwal("every:30m") == {"mode": "interval", "crons": [], "menit": 30}
    assert parse_spesifikasi_jadwal("every:2h") == {"mode": "interval", "crons": [], "menit": 120}
    assert parse_spesifikasi_jadwal("cron:0 */2 * * *")["mode"] == "cron"
    assert parse_spesifikasi_jadwal("off")["mode"] == "off"
    with pytest.raises(ValueError):
        parse_spesifikasi_jadwal("jam 6 pagi")
    with pytest.raises(ValueError):
        parse_spesifikasi_jadwal("every:1m")
    with pytest.raises(ValueError):
        parse_spesifikasi_jadwal("cron:* * *")


def test_pengaturan_sembunyikan_rahasia_dan_validasi_jadwal(client):
    _login_pemilik(client)
    s = session()
    try:
        integrasi.simpan_meta(s, "178414001", "v21.0", "EAAG-secret-token-xyz")
    finally:
        s.close()

    r = client.get("/api/v1/admin/pengaturan")
    assert r.status_code == 200
    kunci_list = {x["kunci"] for x in r.json()["items"]}
    assert "meta_access_token" not in kunci_list
    assert "llm_provider_key" not in kunci_list
    assert "youtube_kuota_harian" not in kunci_list
    assert "youtube_maks_kata_per_run" in kunci_list

    # Tolak ubah kunci rahasia via endpoint pengaturan umum
    r_forbid = client.post(
        "/api/v1/admin/pengaturan",
        json={"kunci": "meta_access_token", "nilai": "palsu"},
        headers={"X-Sigap-CSRF": "1"},
    )
    assert r_forbid.status_code == 403

    # Tolak format jadwal tidak sah
    r_bad = client.post(
        "/api/v1/pemilik/jadwal",
        json={"kunci": "jadwal_sosmed", "spesifikasi": "setiap sore"},
        headers={"X-Sigap-CSRF": "1"},
    )
    assert r_bad.status_code == 400

    # Terima format interval every:45m
    r_ok = client.post(
        "/api/v1/pemilik/jadwal",
        json={"kunci": "jadwal_sosmed", "spesifikasi": "every:45m"},
        headers={"X-Sigap-CSRF": "1"},
    )
    assert r_ok.status_code == 200
    item = next(x for x in r_ok.json()["items"] if x["kunci"] == "jadwal_sosmed")
    assert item["spesifikasi"] == "every:45m"
    assert item["mode"] == "interval"


def test_konfig_crawler_dan_biaya_ai_terpisah_per_tenant(client):
    _login_pemilik(client)
    s = session()
    try:
        k2 = s.query(Klien).filter_by(kode="pemkab-uji-b").first()
        if not k2:
            k2 = Klien(kode="pemkab-uji-b", nama="Pemkab Uji B", domain="ujib.wonten.tech", aktif=True, batas_biaya_ai_harian=25000.0)
            s.add(k2)
            s.flush()
        k2_id = k2.id
        s.add(AiUsage(klien_id=1, waktu=now_utc(), tugas="klasifikasi_berita", model="deepseek-chat",
                      jumlah_item=20, token_masuk=2000, token_keluar=500, biaya_idr=16.0, dipakai_oleh="pipeline", status="sukses"))
        s.add(AiUsage(klien_id=k2_id, waktu=now_utc(), tugas="klasifikasi_sosmed", model="deepseek-chat",
                      jumlah_item=10, token_masuk=1000, token_keluar=300, biaya_idr=8.8, dipakai_oleh="ai_sosmed", status="sukses"))
        if not s.query(Sumber).filter_by(nama="Sumber Global Uji").first():
            s.add(Sumber(klien_id=None, jenis="rss", nama="Sumber Global Uji", url="https://example.com/rss", aktif=True))
        s.commit()
    finally:
        s.close()

    # Ubah konfig crawler khusus klien 2 (matikan Meta & ubah maks kata YouTube = 10)
    r_patch = client.patch(
        f"/api/v1/pemilik/klien/{k2_id}",
        json={"konfig_crawler": {"meta_aktif": False, "youtube_maks_kata": 10}},
        headers={"X-Sigap-CSRF": "1"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["item"]["konfig_crawler"]["meta_aktif"] is False
    assert r_patch.json()["item"]["konfig_crawler"]["youtube_maks_kata"] == 10

    # Cek biaya AI terpisah antar tenant & rincian tugas
    r_ai = client.get("/api/v1/pemilik/biaya-ai?hari=7")
    assert r_ai.status_code == 200
    per_k = {x["klien_id"]: x for x in r_ai.json()["per_klien"]}
    assert per_k[1]["biaya_periode"] >= 16.0
    assert per_k[k2_id]["biaya_periode"] >= 8.8
    assert any(t["tugas"] == "klasifikasi_sosmed" for t in per_k[k2_id]["rincian_tugas"])

    # Cek filter sumber Global (klien_id=0) di Moderasi Pantauan
    r_glob = client.get("/api/v1/pemilik/pantauan?jenis=sumber&klien_id=0")
    assert r_glob.status_code == 200
    assert any(it["klien"] == "Global (Semua Klien)" for it in r_glob.json()["items"])
