import { useCallback, useEffect, useState } from 'react'
import { Clock, Pause, Play, SlidersHorizontal } from 'lucide-react'
import { api, fmtWaktu } from '../api/client'

interface JadwalItem {
  id: string
  kunci: string
  nama: string
  deskripsi: string
  spesifikasi: string
  mode: string
  aktif: boolean
  berjalan_berikutnya: string | null
}

interface ResJadwal {
  scheduler_aktif: boolean
  zona_waktu: string
  items: JadwalItem[]
  pesan?: string
}

interface ParamItem {
  kunci: string
  nilai: string
  jenis: string
  kategori: string
  catatan: string
  diperbarui: string
}

const LABEL_KATEGORI: Record<string, string> = {
  ai: 'AI & Biaya',
  sosmed: 'Crawler Sosmed',
  jadwal: 'Crawler OPD & Toleransi',
  alert: 'Peringatan & Krisis',
  isu: 'Klaster Isu',
  sentimen: 'Sentimen Leksikon',
  laporan: 'Retensi Laporan',
  notifikasi: 'Notifikasi',
  umum: 'Kop & Umum',
}

const PRESET_JADWAL = [
  { label: '2x sehari (06:00,17:00)', val: '06:00,17:00' },
  { label: 'Setiap 30 menit', val: 'every:30m' },
  { label: 'Setiap 1 jam', val: 'every:1h' },
  { label: 'Setiap 2 jam', val: 'every:2h' },
  { label: 'Cron 2 jam (0 */2 * * *)', val: 'cron:0 */2 * * *' },
  { label: 'Pause (Nonaktif)', val: 'off' },
]

export function JadwalCronPanel() {
  const [jadwal, setJadwal] = useState<ResJadwal | null>(null)
  const [editJadwal, setEditJadwal] = useState<Record<string, string>>({})
  const [pesanJadwal, setPesanJadwal] = useState<{ ok: boolean; teks: string } | null>(null)
  const [simpanKey, setSimpanKey] = useState<string | null>(null)

  const [params, setParams] = useState<ParamItem[]>([])
  const [katFilter, setKatFilter] = useState('semua')
  const [cari, setCari] = useState('')
  const [editParam, setEditParam] = useState<Record<string, string>>({})
  const [pesanParam, setPesanParam] = useState<{ ok: boolean; teks: string } | null>(null)

  const muat = useCallback(() => {
    api.get<ResJadwal>('/api/v1/pemilik/jadwal').then(setJadwal).catch(() => {})
    api
      .get<{ items: ParamItem[] }>('/api/v1/admin/pengaturan')
      .then((j) => setParams(j.items.filter((x) => !x.kunci.startsWith('jadwal_'))))
      .catch(() => {})
  }, [])

  useEffect(() => {
    muat()
  }, [muat])

  async function simpanJadwal(kunci: string, spesifikasi: string) {
    setPesanJadwal(null)
    setSimpanKey(kunci)
    try {
      const res = await api.post<ResJadwal>('/api/v1/pemilik/jadwal', { kunci, spesifikasi })
      setJadwal(res)
      setEditJadwal((m) => {
        const n = { ...m }
        delete n[kunci]
        return n
      })
      setPesanJadwal({ ok: true, teks: res.pesan || 'Jadwal diperbarui.' })
    } catch (err) {
      setPesanJadwal({ ok: false, teks: (err as Error).message })
    } finally {
      setSimpanKey(null)
    }
  }

  async function simpanParam(kunci: string, nilaiOverride?: string) {
    setPesanParam(null)
    const nilai = nilaiOverride !== undefined ? nilaiOverride : (editParam[kunci] ?? '')
    try {
      const res = await api.post<{ pesan: string }>('/api/v1/admin/pengaturan', { kunci, nilai })
      setPesanParam({ ok: true, teks: res.pesan })
      muat()
    } catch (err) {
      setPesanParam({ ok: false, teks: (err as Error).message })
    }
  }

  const daftarKategori = Array.from(new Set(params.map((p) => p.kategori)))
  const tersaring = params.filter((p) => {
    if (katFilter !== 'semua' && p.kategori !== katFilter) return false
    const q = cari.trim().toLowerCase()
    return (
      !q ||
      p.kunci.toLowerCase().includes(q) ||
      p.catatan.toLowerCase().includes(q) ||
      (LABEL_KATEGORI[p.kategori] || p.kategori).toLowerCase().includes(q)
    )
  })

  return (
    <div className="space-y-4">
      <div className="kartu space-y-3">
        <div className="kartu-judul flex-wrap !mb-0">
          <span className="flex items-center gap-2">
            <Clock className="w-4 h-4" /> Manajer Jadwal Otomatis (Cron Job Mesin)
          </span>
          {jadwal && (
            <span
              className={`chip ${
                jadwal.scheduler_aktif
                  ? 'bg-emerald-100 text-emerald-900 dark:bg-emerald-950/70 dark:text-emerald-200'
                  : 'bg-amber-100 text-amber-900 dark:bg-amber-950/70 dark:text-amber-200'
              }`}
            >
              {jadwal.scheduler_aktif ? `Scheduler aktif · ${jadwal.zona_waktu}` : 'Scheduler tidak aktif'}
            </span>
          )}
        </div>
        <p className="text-xs teks-redup">
          Perubahan jadwal langsung diterapkan ke mesin APScheduler tanpa restart server. Format didukung: jam harian
          WIB (<code>06:00,17:00</code>), interval berkala (<code>every:30m</code> / <code>every:2h</code>), ekspresi
          crontab 5-kolom (<code>cron:0 */2 * * *</code>), atau <code>off</code> untuk jeda sementara.
        </p>
        {pesanJadwal && <div className={pesanJadwal.ok ? 'pesan-ok' : 'pesan-galat'}>{pesanJadwal.teks}</div>}

        <div className="tblwrap">
          <table className="tabel">
            <thead>
              <tr>
                <th>Tugas Otomatis</th>
                <th>Jadwal Aktif &amp; Preset</th>
                <th>Jalan Berikutnya (WIB)</th>
                <th>Status</th>
                <th className="text-right">Aksi</th>
              </tr>
            </thead>
            <tbody>
              {jadwal?.items.map((j) => {
                const val = editJadwal[j.kunci] ?? j.spesifikasi
                return (
                  <tr key={j.kunci}>
                    <td className="max-w-xs">
                      <div className="font-semibold text-sm">{j.nama}</div>
                      <div className="text-xs teks-redup">{j.deskripsi}</div>
                    </td>
                    <td className="space-y-1 min-w-56">
                      <input
                        className="inp !py-1 text-xs font-mono"
                        value={val}
                        onChange={(e) => setEditJadwal((m) => ({ ...m, [j.kunci]: e.target.value }))}
                        placeholder="06:00,17:00 atau every:1h"
                      />
                      <select
                        className="inp !py-1 text-[11px]"
                        value=""
                        onChange={(e) => {
                          if (e.target.value) setEditJadwal((m) => ({ ...m, [j.kunci]: e.target.value }))
                        }}
                      >
                        <option value="">Pilih preset cepat…</option>
                        {PRESET_JADWAL.map((pr) => (
                          <option key={pr.val} value={pr.val}>
                            {pr.label}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td className="text-xs whitespace-nowrap">
                      {j.berjalan_berikutnya ? fmtWaktu(j.berjalan_berikutnya) : '—'}
                    </td>
                    <td>
                      <span
                        className={`chip ${
                          j.aktif
                            ? 'bg-emerald-100 text-emerald-900 dark:bg-emerald-950/70 dark:text-emerald-200'
                            : 'bg-slate-200 text-slate-800 dark:bg-slate-800 dark:text-slate-200'
                        }`}
                      >
                        {j.aktif ? `aktif (${j.mode})` : 'dijeda'}
                      </span>
                    </td>
                    <td className="text-right whitespace-nowrap space-x-1">
                      <button
                        type="button"
                        className="btn btn-pri btn-sm"
                        disabled={simpanKey === j.kunci}
                        onClick={() => simpanJadwal(j.kunci, val)}
                      >
                        {simpanKey === j.kunci ? 'Menyimpan…' : 'Simpan'}
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={simpanKey === j.kunci}
                        onClick={() => simpanJadwal(j.kunci, j.aktif ? 'off' : '06:00,17:00')}
                        title={j.aktif ? 'Jeda sementara' : 'Aktifkan kembali'}
                      >
                        {j.aktif ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        {!jadwal && <div className="muat">Memuat status jadwal APScheduler…</div>}
      </div>

      <div className="kartu space-y-3">
        <div className="kartu-judul flex-wrap !mb-0">
          <span className="flex items-center gap-2">
            <SlidersHorizontal className="w-4 h-4" /> Parameter Operasional Mesin (Global)
          </span>
          <div className="flex flex-wrap gap-2">
            <select
              className="inp !py-1 text-xs max-w-44"
              value={katFilter}
              onChange={(e) => setKatFilter(e.target.value)}
            >
              <option value="semua">Semua kategori</option>
              {daftarKategori.map((k) => (
                <option key={k} value={k}>
                  {LABEL_KATEGORI[k] || k}
                </option>
              ))}
            </select>
            <input
              className="inp max-w-xs !py-1 text-xs"
              placeholder="Cari parameter atau keterangan…"
              value={cari}
              onChange={(e) => setCari(e.target.value)}
            />
          </div>
        </div>
        <p className="text-xs teks-redup">
          Parameter di bawah ini dibaca langsung oleh mesin. Kunci kredensial rahasia (API Key DeepSeek &amp; Token
          Meta) disembunyikan dari sini dan hanya dapat dikelola di tab <b>AI &amp; Integrasi</b>.
        </p>
        {pesanParam && <div className={pesanParam.ok ? 'pesan-ok' : 'pesan-galat'}>{pesanParam.teks}</div>}
        <div className="tblwrap">
          <table className="tabel">
            <thead>
              <tr>
                <th>Parameter &amp; Kategori</th>
                <th>Nilai</th>
                <th>Penjelasan Fungsi</th>
                <th className="text-right">Simpan</th>
              </tr>
            </thead>
            <tbody>
              {tersaring.map((p) => {
                const val = editParam[p.kunci] ?? p.nilai
                return (
                  <tr key={p.kunci}>
                    <td>
                      <div className="font-mono text-xs font-semibold">{p.kunci}</div>
                      <div className="text-[11px] teks-redup">{LABEL_KATEGORI[p.kategori] || p.kategori}</div>
                    </td>
                    <td>
                      {p.jenis === 'benar_salah' ? (
                        <select
                          className="inp !py-1 text-xs max-w-36"
                          value={val === '1' || val === 'true' ? '1' : '0'}
                          onChange={(e) => {
                            const v = e.target.value
                            setEditParam((m) => ({ ...m, [p.kunci]: v }))
                            simpanParam(p.kunci, v)
                          }}
                        >
                          <option value="1">Aktif (1)</option>
                          <option value="0">Nonaktif (0)</option>
                        </select>
                      ) : (
                        <input
                          type={p.jenis === 'angka' ? 'number' : 'text'}
                          step="any"
                          className="inp !py-1 text-xs max-w-44"
                          value={val}
                          onChange={(e) => setEditParam((m) => ({ ...m, [p.kunci]: e.target.value }))}
                        />
                      )}
                    </td>
                    <td className="text-xs teks-redup">{p.catatan}</td>
                    <td className="text-right">
                      {p.jenis !== 'benar_salah' && (
                        <button type="button" className="btn btn-sm" onClick={() => simpanParam(p.kunci)}>
                          Simpan
                        </button>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
