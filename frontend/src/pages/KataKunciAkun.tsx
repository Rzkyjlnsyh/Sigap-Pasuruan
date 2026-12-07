import { useCallback, useEffect, useState } from 'react'
import { Building2, Globe, KeyRound, Plus, Rss, ShieldAlert, Trash2, X } from 'lucide-react'
import { api, fmtWaktu } from '../api/client'
import type { RatingOpd } from '../api/types'
import { useSesi } from '../App'

interface ItemKata {
  id: number
  kata: string
  aktif: boolean
  dikecualikan?: boolean
  catatan_moderasi?: string
  dibuat_oleh: string
  dibuat: string
  jumlah_artikel: number
}
interface DaftarKataRes {
  kuota: number
  terpakai: number
  jadwal?: string
  items: ItemKata[]
}
interface ItemSitus {
  opd: string
  opd_id?: number
  jenis: string
  situs_id: number
  nama: string
  url: string
  aktif: boolean
  dikecualikan?: boolean
  catatan_moderasi?: string
  status: string
  berita_masuk: number
  terakhir_cek: string | null
  pesan: string
}
interface DaftarSitusRes {
  situs: ItemSitus[]
  jumlah_situs: number
  aktif: number
  bermasalah: number
  belum_dicek: number
  berita_masuk: number
}
interface ItemSumber {
  id: number
  jenis: string
  nama: string
  url: string
  aktif: boolean
  dikecualikan?: boolean
  catatan_moderasi?: string
  interval_jam: number
  terakhir_sync: string | null
  jumlah_terakhir: number
  milik_klien?: boolean
}
interface DaftarSumberRes {
  kuota?: number
  terpakai?: number
  items: ItemSumber[]
}

const TAB = [
  { id: 'kata', label: 'Kata Kunci', ikon: KeyRound, ket: 'Pencarian luas berdasarkan kata kunci — menjaring media berita & isu warga tanpa perlu mendaftarkan akun media sosial.' },
  { id: 'opd', label: 'OPD & Situs Web OPD', ikon: Building2, ket: 'Daftar dinas/OPD beserta alamat website resmi yang dipantau secara berkala.' },
  { id: 'sumber', label: 'Sumber Berita', ikon: Rss, ket: 'Kanal RSS dan portal berita lokal yang ditarik oleh mesin pantauan.' },
] as const
type IdTab = (typeof TAB)[number]['id']

export default function KataKunciAkun() {
  const { bolehUbah } = useSesi()
  const admin = bolehUbah('kata-kunci')
  const [tab, setTab] = useState<IdTab>('kata')

  const [kata, setKata] = useState<DaftarKataRes | null>(null)
  const [opdList, setOpdList] = useState<{ opd_id: number; nama: string; jenis: string; situs?: string }[]>([])
  const [situsRes, setSitusRes] = useState<DaftarSitusRes | null>(null)
  const [sumberRes, setSumberRes] = useState<DaftarSumberRes | null>(null)
  const [cariSitus, setCariSitus] = useState('')
  const [pesan, setPesan] = useState<{ ok: boolean; teks: string } | null>(null)

  const muat = useCallback((signal?: AbortSignal) => {
    api.get<DaftarKataRes>('/api/v1/kata-kunci', { signal }).then(setKata).catch(() => {})
    api.get<RatingOpd>('/api/v1/opd', { signal }).then((r) => setOpdList(r.opd)).catch(() => {})
    api.get<DaftarSitusRes>('/api/v1/admin/situs-opd', { signal }).then(setSitusRes).catch(() => {})
    api.get<DaftarSumberRes>('/api/v1/admin/sumber', { signal }).then(setSumberRes).catch(() => {})
  }, [])

  useEffect(() => {
    const ac = new AbortController()
    muat(ac.signal)
    return () => ac.abort()
  }, [muat])

  async function tambahKata(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setPesan(null)
    const form = e.currentTarget
    const f = new FormData(form)
    try {
      await api.post('/api/v1/kata-kunci', { kata: String(f.get('kata') || '') })
      form.reset()
      setPesan({ ok: true, teks: 'Kata kunci ditambahkan dan langsung masuk antrean pantauan luas.' })
      muat()
    } catch (err) {
      setPesan({ ok: false, teks: (err as Error).message })
    }
  }

  async function hapusKata(id: number) {
    setPesan(null)
    try {
      await api.delete(`/api/v1/kata-kunci/${id}`)
      muat()
    } catch (err) {
      setPesan({ ok: false, teks: (err as Error).message })
    }
  }

  async function tambahOpd(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setPesan(null)
    const form = e.currentTarget
    const f = new FormData(form)
    try {
      await api.post('/api/v1/opd', {
        nama: String(f.get('nama') || ''),
        jenis: String(f.get('jenis') || 'Dinas'),
        situs: String(f.get('situs') || ''),
      })
      form.reset()
      setPesan({ ok: true, teks: 'OPD berhasil ditambahkan.' })
      muat()
    } catch (err) {
      setPesan({ ok: false, teks: (err as Error).message })
    }
  }

  async function tambahSitusOpd(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setPesan(null)
    const form = e.currentTarget
    const f = new FormData(form)
    try {
      await api.post('/api/v1/admin/situs-opd', {
        opd_id: Number(f.get('opd_id')),
        nama: String(f.get('nama') || ''),
        url: String(f.get('url') || ''),
        jenis: String(f.get('jenis') || 'utama'),
      })
      form.reset()
      setPesan({ ok: true, teks: 'Website OPD ditambahkan ke jadwal pantauan.' })
      muat()
    } catch (err) {
      setPesan({ ok: false, teks: (err as Error).message })
    }
  }

  async function tambahSumber(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setPesan(null)
    const form = e.currentTarget
    const f = new FormData(form)
    try {
      await api.post('/api/v1/admin/sumber', {
        jenis: String(f.get('jenis') || 'rss'),
        nama: String(f.get('nama') || ''),
        url: String(f.get('url') || ''),
        interval_jam: Number(f.get('interval_jam') || 6),
        aktif: true,
      })
      form.reset()
      setPesan({ ok: true, teks: 'Sumber berita berhasil ditambahkan.' })
      muat()
    } catch (err) {
      setPesan({ ok: false, teks: (err as Error).message })
    }
  }

  async function hapusSumber(id: number) {
    setPesan(null)
    try {
      await api.delete(`/api/v1/admin/sumber/${id}`)
      muat()
    } catch (err) {
      setPesan({ ok: false, teks: (err as Error).message })
    }
  }

  const aktif = TAB.find((t) => t.id === tab)!
  const situsTersaring = (situsRes?.situs ?? []).filter((s) => {
    const q = cariSitus.trim().toLowerCase()
    return !q || s.opd.toLowerCase().includes(q) || s.url.toLowerCase().includes(q)
  })

  return (
    <div className="space-y-4">
      <div className="flex items-baseline justify-between flex-wrap gap-2">
        <h1 className="text-lg font-bold">Daftar Pantauan</h1>
        <span className="text-xs teks-redup">
          Kelola kata kunci, OPD &amp; website resmi, serta sumber berita pantauan
        </span>
      </div>

      {!admin && (
        <div className="pesan bg-amber-50 text-amber-900 border border-amber-200 dark:bg-amber-950/60 dark:text-amber-200 dark:border-amber-800/60">
          Anda dapat melihat seluruh daftar pantauan. Penambahan dan perubahan hanya dapat dilakukan oleh <b>admin</b>.
        </div>
      )}

      <div className="kartu !p-2">
        <div role="tablist" aria-label="Bagian daftar pantauan" className="flex gap-1 overflow-x-auto">
          {TAB.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={tab === t.id}
              onClick={() => { setTab(t.id); setPesan(null) }}
              className={`btn btn-sm whitespace-nowrap ${tab === t.id ? 'btn-pri' : ''}`}
            >
              <t.ikon className="w-3.5 h-3.5" aria-hidden />
              {t.label}
            </button>
          ))}
        </div>
      </div>

      <p className="text-xs teks-redup -mt-2">{aktif.ket}</p>
      {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}

      {tab === 'kata' && (
        <div className="kartu space-y-4">
          <div className="kartu-judul !mb-0">
            <span>Kata kunci pencarian luas</span>
            <span className="r">
              {kata ? `${kata.terpakai}/${kata.kuota} kuota · jadwal ${kata.jadwal ?? '06:00,17:00'} WIB` : 'Memuat…'}
            </span>
          </div>

          {admin && (
            <form className="flex flex-col sm:flex-row gap-2" onSubmit={tambahKata}>
              <input
                name="kata"
                className="inp flex-1"
                placeholder="Contoh: banjir pasuruan, puskesmas bangil, jalan rusak gempol"
                required
                minLength={2}
                maxLength={60}
              />
              <button type="submit" className="btn btn-pri shrink-0">
                <Plus className="w-4 h-4" aria-hidden />
                Tambah kata kunci
              </button>
            </form>
          )}

          <div className="flex flex-wrap gap-2">
            {kata?.items.map((k) => (
              <span
                key={k.id}
                className={`chip gap-1.5 py-1 px-3 ${
                  k.dikecualikan
                    ? 'bg-amber-100 text-amber-900 border-amber-300 dark:bg-amber-950/70 dark:text-amber-200 dark:border-amber-800'
                    : ''
                }`}
                title={
                  k.dikecualikan
                    ? `Dikecualikan pengelola: ${k.catatan_moderasi || 'tidak aktif di crawler'}`
                    : `${k.jumlah_artikel} artikel cocok · ditambah ${k.dibuat_oleh}`
                }
              >
                {k.dikecualikan && <ShieldAlert className="w-3.5 h-3.5 shrink-0" aria-hidden />}
                <span>{k.kata}</span>
                <b className="tabular-nums teks-redup">{k.jumlah_artikel}</b>
                {k.dikecualikan && <span className="text-[10px] font-semibold">(dikecualikan)</span>}
                {admin && (
                  <button
                    type="button"
                    className="ml-0.5 opacity-70 hover:opacity-100 text-rose-600 dark:text-rose-400"
                    onClick={() => hapusKata(k.id)}
                    aria-label={`Hapus ${k.kata}`}
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </span>
            ))}
          </div>
          {kata && !kata.items.length && <div className="muat">Belum ada kata kunci pantauan.</div>}
        </div>
      )}

      {tab === 'opd' && (
        <div className="space-y-4">
          {admin && (
            <div className="grid lg:grid-cols-2 gap-3">
              <div className="kartu">
                <h3 className="kartu-judul">Tambah OPD baru</h3>
                <form className="grid gap-2" onSubmit={tambahOpd}>
                  <input name="nama" className="inp" placeholder="Nama lengkap OPD, mis. Dinas Kesehatan" required minLength={3} maxLength={160} />
                  <div className="grid grid-cols-2 gap-2">
                    <select name="jenis" className="inp">
                      {['Dinas', 'Badan', 'Bagian Setda', 'Kecamatan', 'RSUD', 'Pemkab', 'Kelurahan', 'Lainnya'].map((j) => (
                        <option key={j} value={j}>{j}</option>
                      ))}
                    </select>
                    <input name="situs" className="inp" placeholder="https://... (opsional)" />
                  </div>
                  <button type="submit" className="btn btn-pri justify-self-start">
                    <Plus className="w-4 h-4" aria-hidden />
                    Simpan OPD
                  </button>
                </form>
              </div>
              <div className="kartu">
                <h3 className="kartu-judul">Tambah website resmi OPD</h3>
                <form className="grid gap-2" onSubmit={tambahSitusOpd}>
                  <select name="opd_id" className="inp" required>
                    <option value="">Pilih OPD…</option>
                    {opdList.map((o) => (
                      <option key={o.opd_id} value={o.opd_id}>{o.nama}</option>
                    ))}
                  </select>
                  <div className="grid grid-cols-2 gap-2">
                    <input name="nama" className="inp" placeholder="Label situs, mis. Portal Utama" required maxLength={120} />
                    <input name="url" className="inp" placeholder="https://dinkes.pasuruankab.go.id" required maxLength={300} />
                  </div>
                  <button type="submit" className="btn btn-pri justify-self-start">
                    <Globe className="w-4 h-4" aria-hidden />
                    Tambahkan situs
                  </button>
                </form>
              </div>
            </div>
          )}

          <div className="kartu">
            <div className="kartu-judul flex-wrap">
              <span>Website OPD dipantau <span className="r ml-1">{situsRes ? `${situsRes.jumlah_situs} situs · ${situsRes.aktif} aktif` : ''}</span></span>
              <input
                className="inp max-w-xs !py-1 text-xs"
                placeholder="Cari OPD atau alamat situs…"
                value={cariSitus}
                onChange={(e) => setCariSitus(e.target.value)}
              />
            </div>
            <div className="tblwrap">
              <table className="tabel">
                <thead>
                  <tr>
                    <th>OPD</th>
                    <th>Website</th>
                    <th>Status</th>
                    <th className="text-right">Berita</th>
                    <th>Terakhir cek</th>
                  </tr>
                </thead>
                <tbody>
                  {situsTersaring.map((s) => (
                    <tr key={s.situs_id}>
                      <td>
                        <div className="font-medium">{s.opd}</div>
                        <div className="text-[11px] teks-redup">{s.jenis}</div>
                      </td>
                      <td className="text-xs max-w-xs truncate">
                        <a href={s.url} target="_blank" rel="noopener noreferrer" className="hover:underline">
                          {s.url}
                        </a>
                      </td>
                      <td>
                        {s.dikecualikan ? (
                          <span
                            className="chip bg-amber-100 text-amber-900 border-amber-300 dark:bg-amber-950/70 dark:text-amber-200 dark:border-amber-800"
                            title={s.catatan_moderasi || 'Dikecualikan pengelola'}
                          >
                            dikecualikan
                          </span>
                        ) : (
                          <span
                            className={`chip ${
                              s.status === 'aktif'
                                ? 'bg-emerald-100 text-emerald-900 border-emerald-200 dark:bg-emerald-950/70 dark:text-emerald-200 dark:border-emerald-800'
                                : 'bg-stone-200 text-stone-800 dark:bg-stone-800 dark:text-stone-200'
                            }`}
                          >
                            {s.status}
                          </span>
                        )}
                      </td>
                      <td className="text-right tabular-nums text-xs">{s.berita_masuk}</td>
                      <td className="text-xs teks-redup whitespace-nowrap">{fmtWaktu(s.terakhir_cek)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {!situsRes && <div className="muat">Memuat daftar website OPD…</div>}
            {situsRes && !situsTersaring.length && <div className="muat">Tidak ada website OPD yang cocok.</div>}
          </div>
        </div>
      )}

      {tab === 'sumber' && (
        <div className="space-y-4">
          {admin && (
            <div className="kartu">
              <h3 className="kartu-judul">
                Tambah sumber berita
                <span className="r">
                  {sumberRes && sumberRes.kuota != null ? `${sumberRes.terpakai ?? 0}/${sumberRes.kuota} kuota klien` : ''}
                </span>
              </h3>
              <form className="grid md:grid-cols-12 gap-2" onSubmit={tambahSumber}>
                <input name="nama" className="inp md:col-span-3" placeholder="Nama media, mis. Radar Pasuruan" required minLength={2} maxLength={80} />
                <select name="jenis" className="inp md:col-span-2">
                  <option value="rss">RSS Feed</option>
                  <option value="html">Portal HTML</option>
                </select>
                <input name="url" className="inp md:col-span-5" placeholder="https://media.id/feed" required maxLength={500} />
                <button type="submit" className="btn btn-pri md:col-span-2">
                  <Plus className="w-4 h-4" aria-hidden />
                  Tambah
                </button>
              </form>
            </div>
          )}

          <div className="kartu">
            <h3 className="kartu-judul">
              Daftar sumber berita aktif
              <span className="r">{sumberRes ? `${sumberRes.items.length} kanal` : ''}</span>
            </h3>
            <div className="tblwrap">
              <table className="tabel">
                <thead>
                  <tr>
                    <th>Nama</th>
                    <th>Jenis</th>
                    <th>Alamat</th>
                    <th>Status</th>
                    <th>Sinkron</th>
                    {admin && <th className="text-right">Aksi</th>}
                  </tr>
                </thead>
                <tbody>
                  {sumberRes?.items.map((s) => (
                    <tr key={s.id}>
                      <td className="font-medium">
                        {s.nama}
                        {s.milik_klien && (
                          <span className="chip ml-1.5 text-[10px]">klien</span>
                        )}
                      </td>
                      <td className="text-xs uppercase teks-redup">{s.jenis}</td>
                      <td className="text-xs max-w-xs truncate">
                        <a href={s.url} target="_blank" rel="noopener noreferrer" className="hover:underline">
                          {s.url}
                        </a>
                      </td>
                      <td>
                        {s.dikecualikan ? (
                          <span
                            className="chip bg-amber-100 text-amber-900 border-amber-300 dark:bg-amber-950/70 dark:text-amber-200"
                            title={s.catatan_moderasi || 'Dikecualikan pengelola'}
                          >
                            dikecualikan
                          </span>
                        ) : s.aktif ? (
                          <span className="chip bg-emerald-100 text-emerald-900 border-emerald-200 dark:bg-emerald-950/70 dark:text-emerald-200">
                            aktif
                          </span>
                        ) : (
                          <span className="chip">nonaktif</span>
                        )}
                      </td>
                      <td className="text-xs teks-redup whitespace-nowrap">
                        {s.jumlah_terakhir} item · {fmtWaktu(s.terakhir_sync)}
                      </td>
                      {admin && (
                        <td className="text-right">
                          {s.milik_klien ? (
                            <button
                              type="button"
                              className="btn btn-sm text-rose-700 dark:text-rose-300"
                              onClick={() => hapusSumber(s.id)}
                              aria-label={`Hapus ${s.nama}`}
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          ) : (
                            <span className="text-[11px] teks-redup">bawaan</span>
                          )}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {!sumberRes && <div className="muat">Memuat sumber berita…</div>}
          </div>
        </div>
      )}
    </div>
  )
}
