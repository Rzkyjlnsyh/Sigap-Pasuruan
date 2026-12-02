import { useCallback, useEffect, useState } from 'react'
import { api, fmtWaktu } from '../api/client'
import type { DaftarAkun, DaftarKata, RatingOpd } from '../api/types'
import { useSesi } from '../App'

export default function KataKunciAkun() {
  const { bolehUbah } = useSesi()
  const admin = bolehUbah('kata-kunci')
  const [kata, setKata] = useState<DaftarKata | null>(null)
  const [akun, setAkun] = useState<DaftarAkun | null>(null)
  const [opdList, setOpdList] = useState<{ opd_id: number; nama: string }[]>([])
  const [pesanKata, setPesanKata] = useState<{ ok: boolean; teks: string } | null>(null)
  const [pesanAkun, setPesanAkun] = useState<{ ok: boolean; teks: string } | null>(null)
  const [pesanOpd, setPesanOpd] = useState<{ ok: boolean; teks: string } | null>(null)

  const muat = useCallback(() => {
    api.get<DaftarKata>('/api/v1/kata-kunci').then(setKata).catch(() => {})
    api.get<DaftarAkun>('/api/v1/akun').then(setAkun).catch(() => {})
    api.get<RatingOpd>('/api/v1/opd').then((r) => setOpdList(r.opd.map((o) => ({ opd_id: o.opd_id, nama: o.nama })))).catch(() => {})
  }, [])
  useEffect(() => { muat() }, [muat])

  async function tambahKata(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    try {
      await api.post('/api/v1/kata-kunci', { kata: String(f.get('kata') || '') })
      setPesanKata({ ok: true, teks: 'Kata kunci ditambahkan — umpan Google News dibuat & arsip lama yang cocok langsung masuk.' })
      muat()
    } catch (err) { setPesanKata({ ok: false, teks: (err as Error).message }) }
  }
  async function hapusKata(id: number) {
    try { await api.delete(`/api/v1/kata-kunci/${id}`); muat() } catch (err) { setPesanKata({ ok: false, teks: (err as Error).message }) }
  }
  async function tambahAkun(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    const opdId = String(f.get('opd_id') || '')
    try {
      await api.post('/api/v1/akun', {
        alamat: String(f.get('alamat') || ''), platform: String(f.get('platform') || '') || undefined,
        opd_id: opdId ? Number(opdId) : undefined,
      })
      setPesanAkun({ ok: true, teks: 'Akun ditambahkan; data ditarik pada jadwal sosmed berikutnya.' })
      muat()
    } catch (err) { setPesanAkun({ ok: false, teks: (err as Error).message }) }
  }
  async function hapusAkun(id: number) {
    try { await api.delete(`/api/v1/akun/${id}`); muat() } catch (err) { setPesanAkun({ ok: false, teks: (err as Error).message }) }
  }
  async function aturOpdAkun(id: number, opdId: string) {
    try {
      await api.post(`/api/v1/akun/${id}`, { opd_id: opdId ? Number(opdId) : undefined })
      muat()
    } catch (err) { setPesanAkun({ ok: false, teks: (err as Error).message }) }
  }
  async function tambahOpd(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    try {
      await api.post('/api/v1/opd', { nama: String(f.get('nama') || ''), jenis: String(f.get('jenis')), situs: String(f.get('situs') || '') })
      setPesanOpd({ ok: true, teks: 'OPD ditambahkan.' })
      muat()
    } catch (err) { setPesanOpd({ ok: false, teks: (err as Error).message }) }
  }

  return (
    <div className="space-y-4">
      <h1 className="text-lg font-bold">Kata Kunci & Akun Pantauan</h1>
      {!admin && <div className="pesan bg-amber-50 text-amber-800 dark:bg-amber-900/30 dark:text-amber-300">Anda dapat melihat daftar pantauan. Menambah/menghapus hanya bisa <b>admin</b>.</div>}
      <div className="grid lg:grid-cols-2 gap-3">
        <div className="kartu">
          <h3 className="kartu-judul">Kata kunci berita <span className="r">{kata ? `${kata.terpakai}/${kata.kuota} · jadwal ${kata.jadwal} WIB` : ''}</span></h3>
          {admin && (
            <form className="flex gap-2 mb-3" onSubmit={tambahKata}>
              <input name="kata" className="inp" placeholder="mis. bupati pasuruan, banjir bangil" required maxLength={60} />
              <button className="btn btn-pri">Tambah</button>
            </form>
          )}
          {pesanKata && <div className={pesanKata.ok ? 'pesan-ok' : 'pesan-galat'}>{pesanKata.teks}</div>}
          <div className="flex flex-wrap gap-1.5">
            {kata?.items.map((k) => (
              <span key={k.id} className="chip border border-stone-300 dark:border-stone-700 gap-1" title={`${k.jumlah_artikel} artikel cocok · oleh ${k.dibuat_oleh}`}>
                {k.kata} <b className="text-stone-400">{k.jumlah_artikel}</b>
                {admin && <button className="text-rose-500 hover:text-rose-700 ml-1" onClick={() => hapusKata(k.id)}>×</button>}
              </span>
            ))}
          </div>
          {!kata && <div className="muat">Memuat…</div>}
        </div>
        <div className="kartu">
          <h3 className="kartu-judul">Tambah akun sosmed <span className="r">{akun ? `${akun.terpakai}/${akun.kuota}` : ''}</span></h3>
          {admin && (
            <form className="grid gap-2" onSubmit={tambahAkun}>
              <input name="alamat" className="inp" placeholder="tempel alamat profil, mis. https://instagram.com/dinkes.kabpas" required />
              <div className="grid grid-cols-2 gap-2">
                <select name="platform" className="inp">
                  <option value="">platform otomatis</option>
                  {['instagram', 'tiktok', 'youtube', 'facebook', 'x'].map((p) => <option key={p} value={p}>{p}</option>)}
                </select>
                <select name="opd_id" className="inp">
                  <option value="">— pilih OPD —</option>
                  {opdList.map((o) => <option key={o.opd_id} value={o.opd_id}>{o.nama}</option>)}
                </select>
              </div>
              <button className="btn btn-pri">Tambah akun</button>
            </form>
          )}
          {pesanAkun && <div className={pesanAkun.ok ? 'pesan-ok' : 'pesan-galat'}>{pesanAkun.teks}</div>}
          {akun && <div className="text-[11px] text-stone-400 mt-2">Kemampuan: {Object.entries(akun.kemampuan_platform).map(([k, v]) => `${k}=${v}`).join(' · ')}</div>}
        </div>
      </div>
      <div className="kartu">
        <h3 className="kartu-judul">Akun yang dipantau <span className="r">{akun?.items.length}</span></h3>
        <div className="tblwrap"><table className="tabel">
          <thead><tr><th>Platform</th><th>Akun</th><th>OPD</th><th>Status data</th><th>Sync terakhir</th><th></th></tr></thead>
          <tbody>
            {akun?.items.map((a) => (
              <tr key={a.id}>
                <td className="capitalize text-xs font-medium">{a.platform}</td>
                <td><a className="hover:underline text-sm" href={a.url} target="_blank" rel="noopener noreferrer">@{a.username}</a></td>
                <td>
                  {admin ? (
                    <select className="inp !py-1 !text-xs max-w-52" value={a.opd_id ?? ''} onChange={(e) => aturOpdAkun(a.id, e.target.value)}>
                      <option value="">— tanpa OPD —</option>
                      {opdList.map((o) => <option key={o.opd_id} value={o.opd_id}>{o.nama}</option>)}
                    </select>
                  ) : (a.opd || '—')}
                </td>
                <td className="text-xs">
                  <span className={`chip ${a.status_terakhir === 'ok' ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300'
                    : a.status_terakhir === 'diblokir' ? 'bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300'
                    : 'bg-stone-200 dark:bg-stone-700'}`}>{a.status_terakhir ?? 'belum ditarik'}</span>
                  {a.pesan_terakhir && <div className="text-stone-400 mt-0.5 max-w-64 truncate" title={a.pesan_terakhir}>{a.pesan_terakhir}</div>}
                </td>
                <td className="text-xs whitespace-nowrap">{fmtWaktu(a.terakhir_sync)}</td>
                <td>{admin && <button className="btn btn-sm" onClick={() => hapusAkun(a.id)}>🗑</button>}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
        {!akun && <div className="muat">Memuat…</div>}
      </div>
      {admin && (
        <div className="kartu">
          <h3 className="kartu-judul">Tambah OPD / unit</h3>
          <form className="grid md:grid-cols-5 gap-2 items-end" onSubmit={tambahOpd}>
            <label className="md:col-span-2"><span className="label">Nama resmi</span><input name="nama" className="inp" required maxLength={160} /></label>
            <label><span className="label">Jenis</span>
              <select name="jenis" className="inp">
                {['Dinas', 'Badan', 'Bagian Setda', 'Kecamatan', 'RSUD', 'Kelurahan', 'Pemkab', 'Lainnya'].map((j) => <option key={j}>{j}</option>)}
              </select></label>
            <label className="md:col-span-1"><span className="label">Situs</span><input name="situs" className="inp" placeholder="https://…" /></label>
            <div><button className="btn btn-pri">Tambah OPD</button></div>
          </form>
          {pesanOpd && <div className={pesanOpd.ok ? 'pesan-ok' : 'pesan-galat'}>{pesanOpd.teks}</div>}
        </div>
      )}
    </div>
  )
}
