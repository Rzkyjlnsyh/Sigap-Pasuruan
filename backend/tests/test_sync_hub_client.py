"""Uji sinkronisasi Hub <-> Klien (ekspor inkremental, UPSERT anti-duplikat, pantauan, dan keamanan kunci API)."""
from __future__ import annotations

from app.api.mesin import kunci_baru, sidik
from app.db import now_utc, session
from app.models import Artikel, ArtikelKlien, Klien, KontenSosmed, Mention
from app.services.sync_client import terapkan_paket_hub
from app.services.sync_hub import ekspor_inkremental, terima_pantauan_klien


def test_sync_hub_tolak_kunci_tidak_sah(client):
    r = client.get("/api/mesin/v1/sync/tarik")
    assert r.status_code == 401
    r2 = client.get("/api/mesin/v1/sync/tarik", headers={"Authorization": "Bearer sgp_palsu"})
    assert r2.status_code == 401


def test_sync_hub_ekspor_dan_client_upsert_anti_duplikat(client):
    kunci = kunci_baru()
    s = session()
    try:
        k = s.get(Klien, 1)
        assert k is not None
        k.api_kunci_hash = sidik(kunci)

        art = Artikel(
            tautan="https://example.com/berita-pasuruan-1",
            judul="Perbaikan Jalan Kabupaten Pasuruan",
            ringkas="Jalan rusak di Bangil mulai diperbaiki.",
            media="Media Uji",
            feed="rss",
            tanggal="2026-12-12",
            hash_isi="sync_hash_001",
            pertama_dilihat=now_utc(),
            terakhir_dilihat=now_utc(),
        )
        s.add(art)
        s.flush()
        s.add(ArtikelKlien(artikel_id=art.id, klien_id=1, kata_kunci="jalan"))
        s.add(Mention(
            artikel_id=art.id, topik="Infrastruktur", opd="Dinas PU",
            sentimen="positif", lokasi="Bangil", presisi="T3",
        ))
        s.add(KontenSosmed(
            klien_id=1, platform="tiktok", external_id="TT-SYNC-1",
            url="https://tiktok.com/@warga/video/1", akun="warga-abc123",
            jenis_akun="warga", jenis_konten="video", teks="Pasuruan bersih",
            tanggal="2026-12-12", sentimen="positif", topik="Lingkungan",
            diambil_pada=now_utc(), pertama_dilihat=now_utc(), diperbarui=now_utc(),
        ))
        s.commit()

        # Uji ekspor via API Hub
        r = client.get("/api/mesin/v1/sync/tarik", headers={"Authorization": f"Bearer {kunci}"})
        assert r.status_code == 200
        paket = r.json()
        assert any(a["hash_isi"] == "sync_hash_001" for a in paket["artikel"])
        assert any(x["external_id"] == "TT-SYNC-1" for x in paket["sosmed"])

        # Uji terapkan_paket_hub ke tenant uji terpisah (simulasi DB klien) — jalankan 2x anti-duplikat
        k2 = s.query(Klien).filter_by(kode="pemkab-simulasi").first()
        if not k2:
            k2 = Klien(kode="pemkab-simulasi", nama="Pemkab Simulasi", aktif=True)
            s.add(k2)
            s.commit()
        h1 = terapkan_paket_hub(s, k2.id, paket)
        h2 = terapkan_paket_hub(s, k2.id, paket)
        assert h1["sosmed_baru"] >= 1
        assert h2["artikel_baru"] == 0 and h2["sosmed_baru"] == 0

        # Uji dorong pantauan dari klien ke Hub
        r_push = client.post(
            "/api/mesin/v1/sync/pantauan",
            json={"kata_kunci": [{"kata": "jalan bangil", "aktif": True}]},
            headers={"Authorization": f"Bearer {kunci}"},
        )
        assert r_push.status_code == 200
        assert r_push.json()["status"] == "sukses"
    finally:
        s.close()
