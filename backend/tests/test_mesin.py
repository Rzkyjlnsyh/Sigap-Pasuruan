"""Tes API mesin ber-kunci: penerbitan klien, autentikasi Bearer, tenant terpisah, kuota, ekspor."""
from __future__ import annotations

import pytest


@pytest.fixture()
def kunci_pemilik(monkeypatch):
    monkeypatch.setenv("SIGAP_OWNER_API_KEY", "kunci-pemilik-uji-1234567890")
    return "Bearer kunci-pemilik-uji-1234567890"


@pytest.fixture()
def klien_baru(auth, kunci_pemilik):
    """Buat klien unik per test via endpoint pemilik; kembalikan (kode, header Bearer klien)."""
    from uuid import uuid4

    kode = f"klien-{uuid4().hex[:10]}"
    r = auth.post("/api/mesin/v1/klien", json={"kode": kode, "nama": "Klien Uji X"},
                  headers={"Authorization": kunci_pemilik})
    assert r.status_code == 200, r.text
    kunci = r.json()["kunci_api"]
    return kode, {"Authorization": f"Bearer {kunci}"}


def test_pendaftaran_klien_wajib_kunci_pemilik(auth):
    r = auth.post("/api/mesin/v1/klien", json={"kode": "tanpa-izin", "nama": "Nama Yasa"},
                  headers={"Authorization": "Bearer salah"})
    assert r.status_code == 403


def test_bearer_tak_sah_ditolak(client):
    assert client.get("/api/mesin/v1/data", headers={"Authorization": "Bearer sgp_ngasal"}).status_code == 401
    assert client.get("/api/mesin/v1/data").status_code == 401  # tanpa header


def test_data_dan_tenant_terpisah(auth, klien_baru):
    kode, header = klien_baru
    r = auth.get("/api/mesin/v1/data", headers=header)
    assert r.status_code == 200
    assert r.json()["klien"]["kode"] == kode
    # admin dasbor (sesi) TIDAK bisa masuk lewat endpoint mesin tanpa Bearer
    assert auth.get("/api/mesin/v1/data").status_code == 401


def test_kata_kunci_kuota_dan_audit(auth, klien_baru):
    kode, header = klien_baru
    r = auth.post("/api/mesin/v1/kata-kunci", json={"kata": "kata mesin uji"}, headers=header)
    assert r.status_code == 200
    r = auth.post("/api/mesin/v1/kata-kunci", json={"kata": "kata mesin uji"}, headers=header)
    assert r.status_code == 409
    # hapus
    daftar = auth.get("/api/mesin/v1/kata-kunci", headers=header).json()
    kid = next(i["id"] for i in daftar["items"] if i["kata"] == "kata mesin uji")
    assert auth.delete(f"/api/mesin/v1/kata-kunci/{kid}", headers=header).status_code == 200
    # audit tercatat
    audit = auth.get("/api/v1/admin/audit").json()["items"]
    assert any(f"klien:{kode}" in (a["aktor"] or "") for a in audit)


def test_ekspor_dengan_bearer(auth, klien_baru):
    _kode, header = klien_baru
    r = auth.get("/api/mesin/v1/ekspor", params={"format": "csv"}, headers=header)
    assert r.status_code == 200
    assert r.content[:3] == b"\xef\xbb\xbf" or r.content[:1] == b"T"


def test_kunci_dinonaktifkan_ditolak(auth, klien_baru):
    from app.db import session
    from app.models import Klien

    kode, header = klien_baru
    s = session()
    k = s.query(Klien).filter_by(kode=kode).first()
    k.aktif = False
    s.commit()
    s.close()
    r = auth.get("/api/mesin/v1/data", headers=header)
    assert r.status_code == 401
