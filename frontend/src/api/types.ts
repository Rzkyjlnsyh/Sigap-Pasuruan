/** Tipe data API SIGAP — selaras dengan backend (FastAPI/Pydantic). */

export interface RingkasanKabupaten {
  cakupan: string
  jumlah: number
  negatif: number
  netral: number
  positif: number
  persen_negatif: number
}

export interface ItemIsu {
  topik: string
  opd: string
  jumlah: number
  negatif: number
  positif: number
  netral: number
  kritis: number
  kecamatan: [string, number][]
  terbaru: string
  tingkat: 'kritis' | 'perhatian' | 'pantau'
  contoh: ContohBerita[]
  tindak?: TindakLanjut
}

export interface ContohBerita {
  judul: string
  tautan: string | null
  media: string
  tanggal: string
  sentimen: string
  topik?: string
  lokasi: string
  presisi: string
  urgensi: number | null
  ringkas_ai: string | null
}

export interface TindakLanjut {
  id: number
  status: string
  tingkat?: string | null
  opd_tujuan: string | null
  catatan: string | null
  bukti_url: string | null
  diubah_oleh: string | null
  diubah: string | null
  dibuat: string | null
  riwayat: RiwayatIsu[]
}

export interface RiwayatIsu {
  waktu: string
  oleh: string
  status_lama: string | null
  status_baru: string
  opd_tujuan: string | null
  catatan: string | null
  bukti_url: string | null
}

export interface Berita {
  id: number
  judul: string
  tautan: string | null
  terbit: string
  tanggal: string
  media: string
  ringkas: string
  topik: string
  opd: string
  sentimen: 'positif' | 'netral' | 'negatif'
  skor: number
  keyakinan: number
  intensitas: string | null
  urgensi: number | null
  krisis: boolean
  target: string | null
  lokasi: string
  presisi: string
  lokasi_bukti: string
  wilayah_jenis: string
  fokus: string
  ringkas_ai: string | null
  alasan_ai: string | null
  berlabel_ai: boolean
  model: string | null
  dikoreksi?: string[]
}

export interface Ringkasan {
  dibuat: string
  rentang: { awal: string; akhir: string }
  jumlah_total: number
  berlabel_ai: number
  kabupaten: {
    semua: RingkasanKabupaten
    hari_ini: number
    tujuh_hari: RingkasanKabupaten
    tiga_puluh_hari: RingkasanKabupaten
  }
  kota_only: { jumlah: number; hari_ini: number }
  harian: { tanggal: string; jumlah: number; positif: number; netral: number; negatif: number }[]
  per_media_30: [string, number][]
  per_topik_30: [string, number][]
  per_opd_30: [string, number][]
  per_kecamatan_30: [string, number][]
  presisi: Record<string, number>
  presisi_30: Record<string, number>
  isu: ItemIsu[]
  contoh_negatif: ContohBerita[]
  sinkron: {
    terakhir: string | null
    status: string | null
    masuk: number
    diterima: number
    pesan: string | null
  }
  sumber: { nama: string; jenis: string; aktif: boolean; terakhir_sync: string | null; jumlah_terakhir: number; interval_jam: number }[]
  jadwal: { pipeline: string; laporan: string }
}

export interface Peringatan {
  id: number
  jenis: string
  tingkat: string
  judul: string
  isi: string
  tautan: string
  dibuat: string
  terkirim: string | null
  status_kirim: string | null
  dibaca_oleh: string | null
  dibaca: string | null
}

export interface DaftarBerita {
  total: number
  halaman: number
  per_halaman: number
  items: Berita[]
}

export interface SosmedItem {
  id: number
  platform: string
  akun: string | null
  nama_tampil: string | null
  jenis_akun: string | null
  opd: string | null
  waktu: string
  tanggal: string | null
  jenis_konten: string | null
  teks: string
  tagar: string | null
  suka: number | null
  komentar: number | null
  bagikan: number | null
  tayang: number | null
  url: string | null
  sumber: string | null
  sentimen: string | null
  topik: string | null
  lokasi: string | null
  lokasi_tag: string | null
}

export interface PantauanSosmed {
  hari: number
  items: SosmedItem[]
  komentar: { platform: string; waktu: string; teks: string; suka: number | null; sentimen: string | null; topik: string | null }[]
  lembar_terakhir: string
  lembar_aktif: boolean
  ringkasan: {
    total: number
    platform: Record<string, number>
    jenis_akun: Record<string, number>
    sentimen: Record<string, number>
    topik: [string, number][]
    interaksi: number
    komentar_negatif: number
  }
}

export interface AkunSosmedSkor {
  akun_id: number
  platform: string
  username: string
  url: string
  status: string
  pesan: string | null
  terakhir_sync: string
  posting_7h: number | null
  posting_30h: number | null
  posting_terakhir: string | null
  pengikut: number | null
  skor: number | null
  cakupan: string
  asal: string
  komponen?: Record<string, number>
}

export interface RatingOpd {
  dibuat: string
  target_posting_30h: number
  metode: string
  kemampuan_platform: Record<string, string>
  opd: {
    opd_id: number
    nama: string
    jenis: string
    situs: string
    skor: number | null
    nilai: string
    jumlah_akun: number
    akun_bernilai: number
    posting_30h: number | null
    akun: AkunSosmedSkor[]
    sebagian: boolean
    keterangan: string
    peringkat?: number
  }[]
  akun_tanpa_opd: AkunSosmedSkor[]
}

export interface DaftarKata {
  kuota: number
  terpakai: number
  items: { id: number; kata: string; aktif: boolean; dibuat_oleh: string; dibuat: string; jumlah_artikel: number }[]
  jadwal: string
}

export interface DaftarAkun {
  kuota: number
  terpakai: number
  items: {
    id: number
    platform: string
    username: string
    url: string
    aktif: boolean
    asal: string
    opd_id: number | null
    opd: string | null
    status_terakhir: string | null
    pesan_terakhir: string | null
    terakhir_sync: string | null
  }[]
  kemampuan_platform: Record<string, string>
}

export interface RatingOpdUntukKelola {
  opd: { opd_id: number; nama: string; jenis: string; aktif?: boolean }[]
}

export interface LaporanItem {
  id: number
  jenis: string
  periode_awal: string
  periode_akhir: string
  judul: string
  berkas: string
  ukuran: number
  dibuat: string
  dibuat_oleh: string
  catatan: string | null
}

export interface PetaData {
  hari: number
  sejak: string
  per_kecamatan: Record<string, { jumlah: number; negatif: number }>
  berlokasi: Berita[]
  antrean_t4: Berita[]
  presisi: Record<string, number>
}

export interface Pengguna {
  id: number
  nama_pengguna: string
  nama_tampil: string | null
  peran: string
  aktif: boolean
  dibuat: string
  terakhir_masuk: string
  terkunci_sampai: string | null
}

export interface Kategori {
  id: number
  pola: string
  topik: string
  opd: string
  sla_jam: number
  aktif: boolean
  urutan: number
  diubah: string
}

export interface Sumber {
  id: number
  jenis: 'rss' | 'html'
  nama: string
  url: string
  aktif: boolean
  interval_jam: number
  terakhir_sync: string | null
  jumlah_terakhir: number
  catatan: string
}

export interface PengaturanItem {
  kunci: string
  nilai: string
  jenis: 'teks' | 'angka' | 'benar_salah'
  kategori: string
  catatan: string
  diperbarui: string
}

export interface AuditItem {
  waktu: string
  aktor: string
  aksi: string
  entitas: string
  nilai_lama: string | null
  nilai_baru: string | null
  ip: string
}

export interface Kesehatan {
  artikel: number
  mentions: number
  berlabel_ai: number
  negatif: number
  sumber_aktif: number
  kategori_aktif: number
  laporan: number
  ai: { panggilan: number; token_masuk: number; token_keluar: number; biaya_total: number; biaya_hari_ini: number }
  run_terakhir: { mulai: string; selesai: string; status: string; jumlah_masuk: number; jumlah_diterima: number; pesan: string | null }[]
  job: { nama: string | null; mulai: string | null; selesai: string | null; kode: number | null }
}

export interface Akurasi {
  target_sampel: number
  sentimen: {
    ditinjau: number
    benar: number
    persen: number | null
    recall_negatif?: number | null
    per_sumber: Record<string, { ditinjau: number; benar: number; persen: number }>
  }
  topik: { ditinjau: number; benar: number; persen: number | null; per_sumber: Record<string, { ditinjau: number; benar: number; persen: number }> }
  lokasi: { ditinjau: number; benar: number; persen: number | null; per_sumber: Record<string, { ditinjau: number; benar: number; persen: number }> }
}

export interface Saya {
  nama: string
  pengguna: string
  peran: string
  klien?: string
}

export interface SitusOpd {
  opd: string
  jenis: string
  situs_id: number
  nama: string
  url: string
  aktif: boolean
  status: 'aktif' | 'tanpa_berita' | 'galat' | 'tidak_terjangkau' | 'dialihkan' | 'belum_dicek'
  http: number
  tls_sah: boolean | null
  terakhir_cek: string | null
  terbit_terakhir: string | null
  jumlah_terbaca: number
  pesan: string
  berita_masuk: number
}

export interface SitusOpdRingkas {
  situs: SitusOpd[]
  jumlah_situs: number
  aktif: number
  bermasalah: number
  belum_dicek: number
  berita_masuk: number
}

export interface KonfigurasiAI {
  url: string
  model: string
  siap: boolean
  sumber: 'panel' | 'environment' | 'bawaan'
  kunci_samar: string
  kunci_ada: boolean
  dapat_diubah: boolean
}
