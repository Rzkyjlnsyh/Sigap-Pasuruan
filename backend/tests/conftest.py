"""Fixture pytest: app + TestClient + DB sementara + pengguna admin."""
from __future__ import annotations

import os
import tempfile

os.environ.setdefault("SIGAP_ENVIRONMENT", "test")
os.environ.setdefault("SIGAP_SCHEDULER_ENABLED", "false")
os.environ.setdefault("SIGAP_COOKIE_SECURE", "false")
_fd, _path = tempfile.mkstemp(suffix=".db")
os.environ["SIGAP_DATABASE_URL"] = f"sqlite:///{_path.replace(os.sep, '/')}"
os.close(_fd)

# Longgarkan pembatas laju untuk lingkungan tes (login berulang antar kasus)
# dengan memutasikan objek yang sudah terikat di modul-modul pemakai.
import pytest  # noqa: E402

from app.core import rate_limit as _rl  # noqa: E402


def longgarkan_limiter() -> None:
    """Terapkan batas longgar. Dipanggil ulang oleh fixture autouse di bawah karena
    test_import_all me-reload modul rate_limit (membuat instance limiter baru yang ketat)."""
    _rl.limiter_login.maks = 100000
    _rl.limiter_login.detik = 60
    _rl.limiter_api.maks = 1000000
    _rl.limiter_api.detik = 60


longgarkan_limiter()


@pytest.fixture(autouse=True)
def _limiter_longgar_setiap_test():
    """Jaminan limiter tetap longgar sebelum tiap test — kebal terhadap reload modul."""
    longgarkan_limiter()
    yield

from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session")
def client():
    from app.main import app

    with TestClient(app) as c:
        # buat pengguna admin untuk tes
        from app.core.security import hash_sandi
        from app.db import now_utc, session
        from app.models import Klien, Pengguna

        s = session()
        k = s.query(Klien).first()
        if not s.query(Pengguna).filter_by(nama_pengguna="admin").first():
            s.add(Pengguna(klien_id=k.id, nama_pengguna="admin", nama_tampil="Admin Tes",
                           peran="admin", sandi_hash=hash_sandi("SandiKuat12345"), aktif=True, dibuat=now_utc()))
            s.commit()
        s.close()
        yield c


@pytest.fixture()
def auth(client):
    """Client yang sudah login + header CSRF siap pakai."""
    r = client.post("/api/v1/auth/masuk", json={"username": "admin", "password": "SandiKuat12345"})
    assert r.status_code == 200, r.text
    client.headers.update({"X-Sigap-CSRF": "1"})
    yield client
    client.headers.pop("X-Sigap-CSRF", None)
    client.post("/api/v1/auth/keluar")


@pytest.fixture()
def seed_artikel():
    """3 artikel contoh (2 negatif 1 positif) milik klien pertama."""
    from datetime import timedelta

    from app.db import now_utc, session
    from app.models import Artikel, ArtikelKlien, Klien, Mention

    s = session()
    k = s.query(Klien).first()
    now = now_utc()
    tgl = (now + timedelta(hours=7)).date().isoformat()
    ids = []
    data = [
        ("Jalan rusak parah di Kecamatan Bangil mengganggu warga", "negatif", 4, "Bangil", "Infrastruktur jalan & jembatan"),
        ("Banjir merendam perumahan di Pandaan akibat drainase tersumbat", "negatif", 5, "Pandaan", "Bencana & kedaruratan"),
        ("Pemkab Pasuruan canangkan pengaspalan jalan lingkar Gempol", "positif", None, "Gempol", "Infrastruktur jalan & jembatan"),
    ]
    for i, (judul, sent, urg, lok, topik) in enumerate(data):
        a = Artikel(tautan=f"https://contoh.id/{i}", judul=judul, ringkas="ringkasan", media="Uji Media",
                    feed="Uji", terbit=now, tanggal=tgl, hash_isi=f"hash-uji-{i}",
                    pertama_dilihat=now, terakhir_dilihat=now)
        s.add(a)
        s.flush()
        s.add(Mention(artikel_id=a.id, topik=topik, opd="DPUPR", sentimen=sent, sentimen_leksikon=sent,
                      skor_leksikon=-3 if sent == "negatif" else 1, keyakinan=0.7, urgensi=urg,
                      lokasi=lok, presisi="T3", wilayah_jenis="Kabupaten", fokus="Pemkab & OPD", diperbarui=now))
        s.add(ArtikelKlien(artikel_id=a.id, klien_id=k.id, kata_kunci="pasuruan"))
        ids.append(a.id)
    s.commit()
    s.close()
    yield ids
    s = session()
    for aid in ids:
        a = s.get(Artikel, aid)
        if a:
            s.delete(a)
    s.commit()
    s.close()
