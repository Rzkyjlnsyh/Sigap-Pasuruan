"""Model basis data SIGAP (SQLAlchemy 2.0, deklaratif Mapped).

Port dari skema SQLite repo lama dengan perbaikan:
  * kolom waktu bertipe DateTime (naive-UTC), bukan teks ISO;
  * kunci asing & indeks eksplisit;
  * nama indeks konsisten agar migrasi Alembic deterministik.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.db import now_utc


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return now_utc()


# ============================================================ identitas & akses
class Klien(Base):
    """Tenant (mis. Pemkab Pasuruan) — unit pemisahan data & kuota."""

    __tablename__ = "klien"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kode: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    nama: Mapped[str] = mapped_column(String(160))
    api_kunci_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    domain: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    lisensi_mulai: Mapped[str] = mapped_column(String(10), default="2026-02-01", nullable=False)
    lisensi_sampai: Mapped[str] = mapped_column(String(10), default="2027-02-28", nullable=False)
    kuota_kata_kunci: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    kuota_akun: Mapped[int] = mapped_column(Integer, default=80, nullable=False)
    kuota_sumber: Mapped[int] = mapped_column(Integer, default=25, nullable=False)
    kuota_situs_opd: Mapped[int] = mapped_column(Integer, default=120, nullable=False)
    batas_biaya_ai_harian: Mapped[float] = mapped_column(Float, default=50000.0, nullable=False)
    # kanal notifikasi per klien (kredensial kanal tetap di .env)
    notif_email: Mapped[str] = mapped_column(String(400), default="")
    notif_telegram: Mapped[str] = mapped_column(String(200), default="")
    notif_wa: Mapped[str] = mapped_column(String(200), default="")
    koran_telegram: Mapped[str] = mapped_column(String(200), default="")
    lembar_sosmed: Mapped[str] = mapped_column(String(300), default="")
    lembar_platform: Mapped[str] = mapped_column(String(120), default="tiktok", nullable=False)
    lembar_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    meta_page_ids: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    konfig_crawler: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    lembar_terakhir: Mapped[datetime | None] = mapped_column(DateTime)
    dibuat: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Pengguna(Base):
    """Akun dasbor (RBAC): admin, analis, operator, pimpinan, opd."""

    __tablename__ = "pengguna"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    klien_id: Mapped[int] = mapped_column(ForeignKey("klien.id", ondelete="CASCADE"), nullable=False, index=True)
    nama_pengguna: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    nama_tampil: Mapped[str] = mapped_column(String(60))
    peran: Mapped[str] = mapped_column(String(12), default="analis", nullable=False, index=True)
    sandi_hash: Mapped[str] = mapped_column(String(200), nullable=False)
    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    gagal: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    kunci_sampai: Mapped[datetime | None] = mapped_column(DateTime)
    # MFA TOTP (opt-in): rahasia base32; NULL = MFA nonaktif.
    totp_rahasia: Mapped[str | None] = mapped_column(String(64))
    # kode pemulihan sekali-pakai (disimpan sebagai sidik SHA-256; dipakai = MFA dimatikan agar di-daftar-ulang)
    totp_pulih_hash: Mapped[str | None] = mapped_column(String(64))
    dibuat: Mapped[datetime] = mapped_column(DateTime, default=_now)
    terakhir_masuk: Mapped[datetime | None] = mapped_column(DateTime)


class Sesi(Base):
    """Sesi login — DB hanya menyimpan sidik (SHA-256) token, bukan tokennya."""

    __tablename__ = "sesi"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    pengguna_id: Mapped[int] = mapped_column(
        ForeignKey("pengguna.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dibuat: Mapped[datetime] = mapped_column(DateTime, default=_now)
    kedaluwarsa: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    ip: Mapped[str] = mapped_column(String(45), default="")
    ua: Mapped[str] = mapped_column(String(200), default="")


class KataKunci(Base):
    """Kata kunci pantauan per klien → menjadi umpan Google News + saringan relevansi."""

    __tablename__ = "kata_kunci"
    __table_args__ = (UniqueConstraint("klien_id", "kata", name="uq_kata_klien"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    klien_id: Mapped[int] = mapped_column(ForeignKey("klien.id", ondelete="CASCADE"), nullable=False, index=True)
    kata: Mapped[str] = mapped_column(String(60), nullable=False)
    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    dikecualikan: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    catatan_moderasi: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    dibuat_oleh: Mapped[str] = mapped_column(String(64), default="sistem")
    dibuat: Mapped[datetime] = mapped_column(DateTime, default=_now)


# ============================================================ sumber & artikel
class Sumber(Base):
    """Sumber berita (RSS/HTML) yang ditarik pipeline."""

    __tablename__ = "sumber"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    klien_id: Mapped[int | None] = mapped_column(ForeignKey("klien.id", ondelete="SET NULL"), index=True)
    jenis: Mapped[str] = mapped_column(String(8), nullable=False)  # rss | html
    nama: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    dikecualikan: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    catatan_moderasi: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    interval_jam: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    terakhir_sync: Mapped[datetime | None] = mapped_column(DateTime)
    jumlah_terakhir: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    catatan: Mapped[str] = mapped_column(String(120), default="")


class Artikel(Base):
    """Arsip berita (bukti) — teks penuh ringkas + tautan asli."""

    __tablename__ = "artikel"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tautan: Mapped[str | None] = mapped_column(String(700), unique=True)
    judul: Mapped[str] = mapped_column(String(400), nullable=False, index=True)
    ringkas: Mapped[str] = mapped_column(Text, default="")
    media: Mapped[str] = mapped_column(String(120), default="")
    feed: Mapped[str] = mapped_column(String(80), default="")
    terbit: Mapped[datetime | None] = mapped_column(DateTime)
    tanggal: Mapped[str | None] = mapped_column(String(10), index=True)  # YYYY-MM-DD (WIB), untuk agregasi cepat
    kategori_asli: Mapped[str] = mapped_column(String(80), default="")
    hash_isi: Mapped[str] = mapped_column(String(40), index=True)
    pertama_dilihat: Mapped[datetime] = mapped_column(DateTime, default=_now)
    terakhir_dilihat: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Mention(Base):
    """Baris analisis per artikel: label leksikon + label AI + meta NER."""

    __tablename__ = "mentions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    artikel_id: Mapped[int] = mapped_column(
        ForeignKey("artikel.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    topik: Mapped[str] = mapped_column(String(80), default="Lain-lain / belum terklasifikasi", index=True)
    opd: Mapped[str] = mapped_column(String(120), default="Lintas OPD")
    kode_kategori: Mapped[int | None] = mapped_column(ForeignKey("kategori.id", ondelete="SET NULL"))
    sentimen: Mapped[str] = mapped_column(String(8), default="netral", index=True)
    sentimen_leksikon: Mapped[str] = mapped_column(String(8), default="netral")
    skor_leksikon: Mapped[float] = mapped_column(Float, default=0.0)
    keyakinan: Mapped[float] = mapped_column(Float, default=0.4)
    intensitas: Mapped[str | None] = mapped_column(String(8))
    urgensi: Mapped[int | None] = mapped_column(Integer)
    potensi_krisis: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    target: Mapped[str | None] = mapped_column(String(20))
    lokasi: Mapped[str] = mapped_column(String(60), default="", index=True)
    presisi: Mapped[str] = mapped_column(String(2), default="T4")
    lokasi_bukti: Mapped[str] = mapped_column(String(120), default="")
    lokasi_llm: Mapped[str | None] = mapped_column(String(60))
    presisi_llm: Mapped[str | None] = mapped_column(String(2))
    topik_llm: Mapped[str | None] = mapped_column(String(80))
    opd_llm: Mapped[str | None] = mapped_column(String(120))
    kode_kategori_llm: Mapped[int | None] = mapped_column(Integer)
    wilayah_jenis: Mapped[str] = mapped_column(String(20), default="Tidak disebut")
    fokus: Mapped[str] = mapped_column(String(20), default="Umum & wilayah")
    ringkas_ai: Mapped[str | None] = mapped_column(String(220))
    alasan_ai: Mapped[str | None] = mapped_column(String(180))
    model: Mapped[str | None] = mapped_column(String(40))
    prompt_versi: Mapped[str | None] = mapped_column(String(10))
    diubah_oleh: Mapped[str | None] = mapped_column(String(64))
    diperbarui: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class ArtikelKlien(Base):
    """Pemetaan artikel → klien (artikel cocok kata kunci klien itu)."""

    __tablename__ = "artikel_klien"
    artikel_id: Mapped[int] = mapped_column(
        ForeignKey("artikel.id", ondelete="CASCADE"), primary_key=True
    )
    klien_id: Mapped[int] = mapped_column(
        ForeignKey("klien.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    kata_kunci: Mapped[str] = mapped_column(String(60), default="")


class Koreksi(Base):
    """Koreksi label oleh analis (human-in-the-loop) — menimpa label mesin."""

    __tablename__ = "koreksi"
    __table_args__ = (UniqueConstraint("klien_id", "artikel_id", "medan", name="uq_koreksi"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    klien_id: Mapped[int] = mapped_column(ForeignKey("klien.id", ondelete="CASCADE"), nullable=False)
    artikel_id: Mapped[int] = mapped_column(ForeignKey("artikel.id", ondelete="CASCADE"), nullable=False)
    medan: Mapped[str] = mapped_column(String(10), nullable=False)   # sentimen | topik | lokasi
    nilai_mesin: Mapped[str] = mapped_column(String(120), default="")
    sumber_mesin: Mapped[str] = mapped_column(String(10), default="leksikon")  # ai | leksikon
    nilai_baru: Mapped[str] = mapped_column(String(120), nullable=False)
    oleh: Mapped[str] = mapped_column(String(64))
    waktu: Mapped[datetime] = mapped_column(DateTime, default=_now)


# ============================================================ taksonomi & konfigurasi
class Kategori(Base):
    """Taksonomi isu: pola regex → topik + OPD penanggung jawab + SLA."""

    __tablename__ = "kategori"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pola: Mapped[str] = mapped_column(Text, nullable=False)
    topik: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    opd: Mapped[str] = mapped_column(String(120), nullable=False)
    sla_jam: Mapped[int] = mapped_column(Integer, default=48, nullable=False)
    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    urutan: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    dibuat: Mapped[datetime] = mapped_column(DateTime, default=_now)
    diubah: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class Pengaturan(Base):
    """Parameter operasional (ambang, jadwal, tarif, kop) — dibaca pipeline, bukan hardcode."""

    __tablename__ = "pengaturan"
    kunci: Mapped[str] = mapped_column(String(40), primary_key=True)
    nilai: Mapped[str] = mapped_column(String(200), nullable=False)
    jenis: Mapped[str] = mapped_column(String(12), default="teks")     # teks | angka | benar_salah
    kategori: Mapped[str] = mapped_column(String(20), default="umum", index=True)
    catatan: Mapped[str] = mapped_column(String(200), default="")
    diperbarui: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


# ============================================================ AI & sinkronisasi
class AiUsage(Base):
    """Ledger pemakaian AI/API berbayar — transparansi biaya."""

    __tablename__ = "ai_usage"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    klien_id: Mapped[int | None] = mapped_column(ForeignKey("klien.id", ondelete="SET NULL"), index=True)
    waktu: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)
    tugas: Mapped[str] = mapped_column(String(20), nullable=False)      # klasifikasi | youtube | ...
    model: Mapped[str] = mapped_column(String(40), nullable=False)
    jumlah_item: Mapped[int] = mapped_column(Integer, default=0)
    token_masuk: Mapped[int] = mapped_column(Integer, default=0)
    token_keluar: Mapped[int] = mapped_column(Integer, default=0)
    biaya_idr: Mapped[float] = mapped_column(Float, default=0.0)
    dipakai_oleh: Mapped[str] = mapped_column(String(64), default="pipeline")
    status: Mapped[str] = mapped_column(String(10), default="sukses")
    pesan: Mapped[str | None] = mapped_column(String(200))


class NlpCache(Base):
    """Cache hasil LLM per (hash teks, model, versi prompt) — hemat biaya."""

    __tablename__ = "nlp_cache"
    hash: Mapped[str] = mapped_column(String(40), primary_key=True)
    model: Mapped[str] = mapped_column(String(40), primary_key=True)
    prompt_versi: Mapped[str] = mapped_column(String(10), primary_key=True)
    hasil: Mapped[str] = mapped_column(Text, nullable=False)
    waktu: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SyncRun(Base):
    """Riwayat tiap eksekusi pipeline — indikator kesehatan data."""

    __tablename__ = "sync_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mulai: Mapped[datetime] = mapped_column(DateTime, default=_now)
    selesai: Mapped[datetime | None] = mapped_column(DateTime)
    sumber: Mapped[str] = mapped_column(String(40), default="semua", index=True)
    jumlah_masuk: Mapped[int] = mapped_column(Integer, default=0)
    jumlah_diterima: Mapped[int] = mapped_column(Integer, default=0)
    jumlah_gagal: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(10), default="jalan")
    pesan: Mapped[str | None] = mapped_column(Text)


# ============================================================ OPD & sosmed
class Opd(Base):
    """Direktori OPD per klien."""

    __tablename__ = "opd"
    __table_args__ = (UniqueConstraint("klien_id", "nama", name="uq_opd_klien"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    klien_id: Mapped[int] = mapped_column(ForeignKey("klien.id", ondelete="CASCADE"), nullable=False, index=True)
    nama: Mapped[str] = mapped_column(String(160), nullable=False)
    jenis: Mapped[str] = mapped_column(String(20), default="Lainnya")
    situs: Mapped[str] = mapped_column(String(300), default="")
    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sumber: Mapped[str] = mapped_column(String(120), default="")
    dibuat: Mapped[datetime] = mapped_column(DateTime, default=_now)

    situs_web: Mapped[list[OpdSitus]] = relationship(back_populates="opd", cascade="all, delete-orphan", lazy="dynamic")


class OpdSitus(Base):
    """Website resmi per OPD (bisa >1: portal utama, blog, subdomain)."""

    __tablename__ = "opd_situs"
    __table_args__ = (UniqueConstraint("opd_id", "url", name="uq_opd_situs_url"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    opd_id: Mapped[int] = mapped_column(ForeignKey("opd.id", ondelete="CASCADE"), nullable=False, index=True)
    nama: Mapped[str] = mapped_column(String(120), nullable=False)
    url: Mapped[str] = mapped_column(String(300), nullable=False)
    jenis: Mapped[str] = mapped_column(String(20), default="utama")
    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    dikecualikan: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    catatan_moderasi: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    catatan: Mapped[str] = mapped_column(String(200), default="")
    dibuat: Mapped[datetime] = mapped_column(DateTime, default=_now)

    opd: Mapped[Opd] = relationship(back_populates="situs_web")
    pantau: Mapped[SitusPantau] = relationship(back_populates="situs", uselist=False, cascade="all, delete-orphan")


class SitusPantau(Base):
    """Status monitoring tiap website OPD (hasil crawl berkala)."""

    __tablename__ = "situs_pantau"
    __table_args__ = (UniqueConstraint("opd_situs_id", name="uq_situs_pantau"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    opd_situs_id: Mapped[int] = mapped_column(ForeignKey("opd_situs.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="belum_dicek", index=True)
    http: Mapped[int] = mapped_column(Integer, default=0)
    tls_sah: Mapped[bool] = mapped_column(Boolean, default=True)
    terakhir_cek: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    terbit_terakhir: Mapped[str | None] = mapped_column(String(10))
    jumlah_terbaca: Mapped[int] = mapped_column(Integer, default=0)
    pesan: Mapped[str] = mapped_column(String(300), default="")
    dibuat: Mapped[datetime] = mapped_column(DateTime, default=_now)
    diubah: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    situs: Mapped[OpdSitus] = relationship(back_populates="pantau")


class AkunSosmed(Base):
    """Akun media sosial resmi yang dipantau."""

    __tablename__ = "akun_sosmed"
    __table_args__ = (UniqueConstraint("klien_id", "platform", "username", name="uq_akun"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    klien_id: Mapped[int] = mapped_column(ForeignKey("klien.id", ondelete="CASCADE"), nullable=False, index=True)
    opd_id: Mapped[int | None] = mapped_column(ForeignKey("opd.id", ondelete="SET NULL"))
    platform: Mapped[str] = mapped_column(String(12), nullable=False)
    username: Mapped[str] = mapped_column(String(60), nullable=False)
    url: Mapped[str] = mapped_column(String(300), default="")
    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    asal: Mapped[str] = mapped_column(String(120), default="")
    external_id: Mapped[str | None] = mapped_column(String(40), index=True)  # channel ID YouTube (UC…)
    pengikut_daftar: Mapped[int | None] = mapped_column(Integer)  # pengikut menurut daftar resmi OPD 2026
    dibuat_oleh: Mapped[str] = mapped_column(String(64), default="sistem")
    dibuat: Mapped[datetime] = mapped_column(DateTime, default=_now)
    status_terakhir: Mapped[str | None] = mapped_column(String(16))
    pesan_terakhir: Mapped[str | None] = mapped_column(String(300))
    terakhir_sync: Mapped[datetime | None] = mapped_column(DateTime)

    opd: Mapped[Opd | None] = relationship(lazy="joined")


class SosmedSnapshot(Base):
    """Foto profil (pengikut, jumlah posting) tiap kali ditarik."""

    __tablename__ = "sosmed_snapshot"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    akun_id: Mapped[int] = mapped_column(ForeignKey("akun_sosmed.id", ondelete="CASCADE"), nullable=False, index=True)
    waktu: Mapped[datetime] = mapped_column(DateTime, default=_now)
    status: Mapped[str] = mapped_column(String(16), default="ok")
    pengikut: Mapped[int | None] = mapped_column(Integer)
    jumlah_posting: Mapped[int | None] = mapped_column(Integer)
    pesan: Mapped[str] = mapped_column(String(300), default="")


class SosmedPosting(Base):
    """Posting akun resmi (untuk skor keaktifan)."""

    __tablename__ = "sosmed_posting"
    __table_args__ = (
        PrimaryKeyConstraint("akun_id", "external_id", name="pk_sosmed_posting"),
        Index("ix_posting_waktu", "akun_id", "waktu"),
    )
    akun_id: Mapped[int] = mapped_column(ForeignKey("akun_sosmed.id", ondelete="CASCADE"), nullable=False)
    external_id: Mapped[str] = mapped_column(String(40), nullable=False)
    waktu: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    judul: Mapped[str] = mapped_column(String(300), default="")
    tautan: Mapped[str] = mapped_column(String(300), default="")
    suka: Mapped[int | None] = mapped_column(Integer)
    komentar: Mapped[int | None] = mapped_column(Integer)
    ditonton: Mapped[int | None] = mapped_column(Integer)
    dilihat_pertama: Mapped[datetime] = mapped_column(DateTime, default=_now)


class KontenSosmed(Base):
    """Konten sosmed dari lembar pengumpul / YouTube (posting publik + akun resmi)."""

    __tablename__ = "konten_sosmed"
    __table_args__ = (UniqueConstraint("klien_id", "platform", "external_id", name="uq_konten"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    klien_id: Mapped[int] = mapped_column(ForeignKey("klien.id", ondelete="CASCADE"), nullable=False, index=True)
    platform: Mapped[str] = mapped_column(String(12), nullable=False)
    external_id: Mapped[str] = mapped_column(String(40), nullable=False)
    url: Mapped[str | None] = mapped_column(String(400))
    akun: Mapped[str | None] = mapped_column(String(80))          # warga sudah disamarkan saat impor
    nama_tampil: Mapped[str | None] = mapped_column(String(120))
    jenis_akun: Mapped[str | None] = mapped_column(String(12))    # resmi_opd | pemkab | media | tokoh | warga | lembaga | lainnya
    akun_id: Mapped[int | None] = mapped_column(ForeignKey("akun_sosmed.id", ondelete="SET NULL"))
    opd_id: Mapped[int | None] = mapped_column(Integer)
    waktu: Mapped[datetime | None] = mapped_column(DateTime)
    tanggal: Mapped[str | None] = mapped_column(String(10), index=True)
    jenis_konten: Mapped[str | None] = mapped_column(String(12))
    teks: Mapped[str] = mapped_column(Text, default="")
    tagar: Mapped[str | None] = mapped_column(String(200))
    suka: Mapped[int | None] = mapped_column(Integer)
    komentar: Mapped[int | None] = mapped_column(Integer)
    bagikan: Mapped[int | None] = mapped_column(Integer)
    simpan: Mapped[int | None] = mapped_column(Integer)
    tayang: Mapped[int | None] = mapped_column(Integer)
    url_gambar: Mapped[str | None] = mapped_column(String(400))
    lokasi_tag: Mapped[str | None] = mapped_column(String(80))
    sumber: Mapped[str | None] = mapped_column(String(80))
    diambil_pada: Mapped[datetime | None] = mapped_column(DateTime)
    pertama_dilihat: Mapped[datetime] = mapped_column(DateTime, default=_now)
    diperbarui: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)
    sentimen: Mapped[str | None] = mapped_column(String(8), index=True)
    skor: Mapped[float | None] = mapped_column(Float)
    topik: Mapped[str | None] = mapped_column(String(80))
    opd_label: Mapped[str | None] = mapped_column(String(120))
    lokasi: Mapped[str | None] = mapped_column(String(60))
    presisi: Mapped[str | None] = mapped_column(String(2))


class KomentarSosmed(Base):
    """Komentar warga (teks disamarkan @sebutan; identitas tidak disimpan)."""

    __tablename__ = "komentar_sosmed"
    __table_args__ = (UniqueConstraint("klien_id", "platform", "external_id", name="uq_komentar"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    klien_id: Mapped[int] = mapped_column(ForeignKey("klien.id", ondelete="CASCADE"), nullable=False, index=True)
    platform: Mapped[str] = mapped_column(String(12), nullable=False)
    external_id: Mapped[str] = mapped_column(String(40), nullable=False)
    id_posting: Mapped[str] = mapped_column(String(40), default="")
    waktu: Mapped[datetime | None] = mapped_column(DateTime)
    teks: Mapped[str] = mapped_column(Text, default="")
    suka: Mapped[int | None] = mapped_column(Integer)
    dibalas_akun: Mapped[int | None] = mapped_column(Boolean)
    diambil_pada: Mapped[datetime | None] = mapped_column(DateTime)
    sentimen: Mapped[str | None] = mapped_column(String(8))
    skor: Mapped[float | None] = mapped_column(Float)
    topik: Mapped[str | None] = mapped_column(String(80))


# ============================================================ respons & tata kelola
class IsuTindak(Base):
    """Tindak lanjut isu (state machine) per topik per klien."""

    __tablename__ = "isu_tindak"
    __table_args__ = (UniqueConstraint("klien_id", "topik", name="uq_isu_topik"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    klien_id: Mapped[int] = mapped_column(ForeignKey("klien.id", ondelete="CASCADE"), nullable=False, index=True)
    topik: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(12), default="baru", index=True)
    tingkat: Mapped[str | None] = mapped_column(String(12))
    opd_tujuan: Mapped[str | None] = mapped_column(String(160))
    catatan: Mapped[str | None] = mapped_column(String(1000))
    bukti_url: Mapped[str | None] = mapped_column(String(500))
    diubah_oleh: Mapped[str | None] = mapped_column(String(64))
    diubah: Mapped[datetime | None] = mapped_column(DateTime)
    dibuat: Mapped[datetime] = mapped_column(DateTime, default=_now)


class IsuRiwayat(Base):
    """Riwayat perubahan status isu (jejak akuntabilitas)."""

    __tablename__ = "isu_riwayat"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    isu_id: Mapped[int] = mapped_column(ForeignKey("isu_tindak.id", ondelete="CASCADE"), nullable=False, index=True)
    waktu: Mapped[datetime] = mapped_column(DateTime, default=_now)
    oleh: Mapped[str] = mapped_column(String(64), default="")
    status_lama: Mapped[str | None] = mapped_column(String(12))
    status_baru: Mapped[str] = mapped_column(String(12))
    opd_tujuan: Mapped[str | None] = mapped_column(String(160))
    catatan: Mapped[str | None] = mapped_column(String(1000))
    bukti_url: Mapped[str | None] = mapped_column(String(500))


class Peringatan(Base):
    """Keluaran agen (krisis, kepatuhan, pagi, kesehatan) — dedup via kunci_unik."""

    __tablename__ = "peringatan"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    klien_id: Mapped[int | None] = mapped_column(
        ForeignKey("klien.id", ondelete="CASCADE"), index=True
    )
    jenis: Mapped[str] = mapped_column(String(12), index=True)
    tingkat: Mapped[str] = mapped_column(String(10))
    judul: Mapped[str] = mapped_column(String(200))
    isi: Mapped[str] = mapped_column(Text, default="")
    tautan: Mapped[str] = mapped_column(String(500), default="")
    kunci_unik: Mapped[str] = mapped_column(String(200), unique=True)
    dibuat: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)
    terkirim: Mapped[datetime | None] = mapped_column(DateTime)
    status_kirim: Mapped[str | None] = mapped_column(String(300))
    dibaca_oleh: Mapped[str | None] = mapped_column(String(64))
    dibaca: Mapped[datetime | None] = mapped_column(DateTime)


class Laporan(Base):
    """Arsip laporan PDF (harian/mingguan/bulanan/kabar-pagi)."""

    __tablename__ = "laporan"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    klien_id: Mapped[int | None] = mapped_column(ForeignKey("klien.id", ondelete="CASCADE"), index=True)
    jenis: Mapped[str] = mapped_column(String(12), index=True)
    periode_awal: Mapped[str] = mapped_column(String(10))
    periode_akhir: Mapped[str] = mapped_column(String(10))
    judul: Mapped[str] = mapped_column(String(160))
    berkas: Mapped[str] = mapped_column(String(300))
    ukuran: Mapped[int] = mapped_column(Integer, default=0)
    dibuat: Mapped[datetime] = mapped_column(DateTime, default=_now)
    dibuat_oleh: Mapped[str] = mapped_column(String(64), default="sistem")
    catatan: Mapped[str | None] = mapped_column(String(300))


class AuditLog(Base):
    """Jejak audit — append-only + hash-chaining (tamper-evident).

    hash_baru = SHA-256(hash_baru baris sebelumnya + isi baris ini) → mengubah/membuang
    baris lama memutus rantai dan terdeteksi oleh `verifikasi_audit`.
    """

    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    waktu: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)
    aktor: Mapped[str] = mapped_column(String(64), default="-", index=True)
    aksi: Mapped[str] = mapped_column(String(32), index=True)
    entitas: Mapped[str] = mapped_column(String(160), default="")
    nilai_lama: Mapped[str | None] = mapped_column(String(300))
    nilai_baru: Mapped[str | None] = mapped_column(String(300))
    ip: Mapped[str] = mapped_column(String(45), default="")
    hash_sebelumnya: Mapped[str | None] = mapped_column(String(64))
    hash_baru: Mapped[str | None] = mapped_column(String(64), index=True)


class Cadangan(Base):
    """Riwayat cadangan basis data (backup online + uji pulih)."""

    __tablename__ = "cadangan"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    waktu: Mapped[datetime] = mapped_column(DateTime, default=_now)
    berkas: Mapped[str] = mapped_column(String(300))
    ukuran: Mapped[int] = mapped_column(Integer, default=0)
    artikel: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(10), default="ok")
    pesan: Mapped[str | None] = mapped_column(String(300))
