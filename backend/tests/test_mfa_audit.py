"""Tes MFA TOTP (mulai → aktifkan → login wajib kode → pemulihan → nonaktif) dan hash-chaining audit."""
from __future__ import annotations

import pyotp

from app.core.security import sidik
from app.db import session
from app.models import AuditLog, Pengguna

SANDI = "SandiKuat12345"


def _masuk(c, username="admin", sandi=SANDI, kode=None):
    badan = {"username": username, "password": sandi}
    if kode is not None:
        badan["kode_totp"] = kode
    return c.post("/api/v1/auth/masuk", json=badan)


def test_alur_mfa_lengkap(auth):
    # 1. mulai: dapat rahasia + QR
    r = auth.post("/api/v1/auth/totp/mulai")
    assert r.status_code == 200
    mulai = r.json()
    assert mulai["rahasia"] and mulai["otpauth_uri"].startswith("otpauth://totp/")
    assert mulai["qr_data_uri"].startswith("data:image/png;base64,")

    # 2. aktifkan dengan kode TOTP yang benar
    kode_benar = pyotp.TOTP(mulai["rahasia"]).now()
    r = auth.post("/api/v1/auth/totp/aktifkan", json={"rahasia": mulai["rahasia"], "kode": kode_benar})
    assert r.status_code == 200, r.text
    kode_pulih = r.json()["kode_pemulihan"]
    assert len(kode_pulih) == 16

    # status aktif
    assert auth.get("/api/v1/auth/totp").json()["aktif"] is True

    # 3. keluar; login tanpa kode → ditolak dengan pesan khusus
    auth.post("/api/v1/auth/keluar")
    r = _masuk(auth)
    assert r.status_code == 401 and "TOTP" in r.json()["galat"]

    # 4. login dengan kode salah → ditolak
    r = _masuk(auth, kode="000000")
    assert r.status_code == 401 and r.json()["galat"] == "Kode TOTP salah."

    # 5. login dengan kode benar → masuk, respons menyebut mfa aktif
    r = _masuk(auth, kode=pyotp.TOTP(mulai["rahasia"]).now())
    assert r.status_code == 200 and r.json()["mfa"] is True

    # 6. nonaktifkan dengan kode benar
    r = auth.post("/api/v1/auth/totp/nonaktifkan", json={"kode": pyotp.TOTP(mulai["rahasia"]).now()})
    assert r.status_code == 200
    assert auth.get("/api/v1/auth/totp").json()["aktif"] is False

    # 7. login tanpa TOTP lagi → langsung masuk
    auth.post("/api/v1/auth/keluar")
    assert _masuk(auth).status_code == 200


def test_kode_pemulihan_sekali_pakai_dan_mematikan_mfa(auth):
    r = auth.post("/api/v1/auth/totp/mulai")
    mulai = r.json()
    auth.post("/api/v1/auth/totp/aktifkan",
              json={"rahasia": mulai["rahasia"], "kode": pyotp.TOTP(mulai["rahasia"]).now()})
    # ambil kode pemulihan dari DB lewat hash? tidak bisa — ambil ulang via alur: simpan dari respons
    # (aktifkan di atas sudah mengembalikan kode; ulangi alur agar memegang kodenya)
    auth.post("/api/v1/auth/totp/nonaktifkan", json={"kode": pyotp.TOTP(mulai["rahasia"]).now()})
    r = auth.post("/api/v1/auth/totp/mulai")
    mulai = r.json()
    kode_pulih = auth.post(
        "/api/v1/auth/totp/aktifkan",
        json={"rahasia": mulai["rahasia"], "kode": pyotp.TOTP(mulai["rahasia"]).now()},
    ).json()["kode_pemulihan"]

    auth.post("/api/v1/auth/keluar")
    # pemulihan: masuk TANPA authenticator, pakai kode pemulihan
    r = _masuk(auth, kode=kode_pulih)
    assert r.status_code == 200 and r.json()["mfa"] is False, "MFA harus otomatis nonaktif setelah pemulihan"
    s = session()
    p = s.query(Pengguna).filter_by(nama_pengguna="admin").first()
    assert p.totp_rahasia is None and p.totp_pulih_hash is None
    s.close()

    # kode pemulihan yang sama TIDAK bisa dipakai lagi: aktifkan ulang (masih dalam sesi pemulihan)
    mulai2 = auth.post("/api/v1/auth/totp/mulai").json()
    r = auth.post("/api/v1/auth/totp/aktifkan",
                  json={"rahasia": mulai2["rahasia"], "kode": pyotp.TOTP(mulai2["rahasia"]).now()})
    assert r.status_code == 200
    auth.post("/api/v1/auth/keluar")
    r = _masuk(auth, kode=kode_pulih)
    assert r.status_code == 401  # kode pemulihan lama tidak berlaku
    # rapikan: masuk dengan authenticator aktif lalu matikan MFA (wajib — test lain bergantung padanya)
    assert _masuk(auth, kode=pyotp.TOTP(mulai2["rahasia"]).now()).status_code == 200
    r = auth.post("/api/v1/auth/totp/nonaktifkan", json={"kode": pyotp.TOTP(mulai2["rahasia"]).now()})
    assert r.status_code == 200, r.text


def test_aktifkan_dengan_kode_salah_ditolak(auth):
    mulai = auth.post("/api/v1/auth/totp/mulai").json()
    r = auth.post("/api/v1/auth/totp/aktifkan", json={"rahasia": mulai["rahasia"], "kode": "000000"})
    assert r.status_code == 400
    assert auth.get("/api/v1/auth/totp").json()["aktif"] is False  # rahasia sementara TIDAK tersimpan


# ---------------------------------------------------------------- audit chaining
def test_rantai_audit_sah_dan_mendeteksi_perubahan(auth):
    from app.core.audit import verifikasi_audit
    from app.db import session as buat_sesi

    # tulis beberapa aksi (login sebelumnya sudah menulis)
    auth.post("/api/v1/admin/pengaturan", json={"kunci": "skor_negatif", "nilai": "2"})
    s = buat_sesi()
    hasil = verifikasi_audit(s)
    assert hasil["sah"] is True and hasil["total"] >= 3, hasil
    # UJI TAMPER: ubah satu baris lama di belakang → rantai putus
    baris = s.query(AuditLog).order_by(AuditLog.id).all()
    korban = baris[0]
    asli = korban.aksi
    korban.aksi = "aksi_palsu"
    s.commit()
    hasil2 = verifikasi_audit(s)
    assert hasil2["sah"] is False and hasil2["rusak_mulai_id"] == korban.id
    korban.aksi = asli
    s.commit()
    assert verifikasi_audit(s)["sah"] is True
    s.close()


def test_sidik_konsisten():
    assert sidik("a") == sidik("a") != sidik("b")
