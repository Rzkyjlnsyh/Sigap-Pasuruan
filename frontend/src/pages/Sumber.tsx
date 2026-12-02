import { useCallback, useEffect, useState } from 'react'
import { api, fmtWaktu } from '../api/client'
import type { SitusOpdRingkas, Sumber as S } from '../api/types'
import { useSesi } from '../App'

export default function Sumber() {
  const { bolehUbah } = useSesi()
  const admin = bolehUbah('sumber')
  const [items, setItems] = useState<S[]>([])
  const [situs, setSitus] = useState<SitusOpdRingkas | null>(null)
  const [cariSitus, setCariSitus] = useState('')
  const [pesan, setPesan] = useState<{ ok: boolean; teks: string } | null>(null)

  const muat = useCallback(() => {
    api.get<{ items: S[] }>('/api/v1/admin/sumber').then((j) => setItems(j.items)).catch(() => {})
    api.get<SitusOpdRingkas>('/api/v1/admin/situs-opd').then(setSitus).catch(() => {})
  }, [])
  useEffect(() => { muat() }, [muat])

  async function ujiSitus(id: number, opd: string) {
    setPesan(null)
    try {
      const j = await api.post<{ status: string; http: number; jumlah: number; pesan: string }
        >(`/api/v1/admin/situs-opd/${id}/uji`)
      setPesan({
        ok: j.status === 'aktif',
        teks: `${opd}: ${j.status} · HTTP ${j.http} · ${j.jumlah} terbitan terbaca${j.pesan ? ' — ' + j.pesan : ''}`,
      })
      muat()
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) }
  }

  async function toggleSitus(id: number, aktif: boolean) {
    try {
      await api.post(`/api/v1/admin/situs-opd/${id}`, { aktif })
      muat()
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) }
  }

  const warnaStatus = (st: string) =>
    st === 'aktif' ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300'
    : st === 'belum_dicek' ? 'bg-stone-200 text-stone-600 dark:bg-stone-700 dark:text-stone-300'
    : 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300'

  async function simpan(e: React.FormEvent<HTMLFormElement>, id?: number) {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    try {
      await api.post('/api/v1/admin/sumber', {
        id: id ?? undefined, jenis: String(f.get('jenis')), nama: String(f.get('nama')),
        url: String(f.get('url')), interval_jam: Number(f.get('interval_jam')) || 6, aktif: f.get('aktif') === '1',
      })
      setPesan({ ok: true, teks: 'Sumber tersimpan.' })
      muat()
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) }
  }

  async function uji(id: number) {
    setPesan(null)
    try {
      const j = await api.post<{ kode: string; jumlah: number; galat: string | null }>('/api/v1/admin/sumber/uji', { id })
      setPesan({ ok: j.kode.startsWith('2'), teks: `Uji sumber: HTTP ${j.kode}, ${j.jumlah} item${j.galat ? ' — ' + j.galat : ''}` })
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) }
  }

  async function hapus(id: number) {
    try { await api.delete(`/api/v1/admin/sumber/${id}`); muat() } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) }
  }

  return (
    <div className="space-y-4">
      <h1 className="text-lg font-bold">Sumber & Kanal</h1>
      {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}
      {situs && (
        <div className="kartu">
          <h3 className="kartu-judul">
            Website resmi OPD <span className="r">
              {situs.jumlah_situs} situs · {situs.aktif} aktif · {situs.bermasalah} bermasalah · {situs.berita_masuk} terbitan masuk
            </span>
          </h3>
          <div className="flex flex-wrap items-center gap-2 mb-2">
            <input className="inp max-w-xs" placeholder="Cari OPD atau alamat…" value={cariSitus}
              onChange={(e) => setCariSitus(e.target.value)} aria-label="Cari website OPD" />
            <span className="text-xs text-stone-500">Dibaca bergilir tiap 11 jam; tombol Uji membaca sekarang.</span>
          </div>
          <div className="tblwrap max-h-96 overflow-y-auto">
            <table className="tabel">
              <thead><tr><th>OPD</th><th>Alamat</th><th>Status</th><th>Cek terakhir</th><th>Terbit</th><th className="text-right">Masuk</th><th /></tr></thead>
              <tbody>
                {situs.situs
                  .filter((b) => !cariSitus || `${b.opd} ${b.url}`.toLowerCase().includes(cariSitus.toLowerCase()))
                  .map((b) => (
                    <tr key={b.situs_id} className={b.aktif ? '' : 'opacity-50'}>
                      <td className="font-medium">{b.opd}<div className="text-[11px] text-stone-500">{b.jenis}</div></td>
                      <td className="text-xs"><a className="underline break-all" href={b.url} target="_blank" rel="noopener noreferrer">{b.url.replace(/^https?:\/\//, '')}</a></td>
                      <td><span className={`chip ${warnaStatus(b.status)}`}>{b.status.replace('_', ' ')}</span>
                        {b.pesan && <div className="text-[11px] text-stone-500 mt-0.5 max-w-[240px]">{b.pesan}</div>}</td>
                      <td className="text-xs whitespace-nowrap">{b.terakhir_cek ? fmtWaktu(b.terakhir_cek) : '—'}</td>
                      <td className="text-xs tabular-nums">{b.terbit_terakhir || '—'}</td>
                      <td className="text-right tabular-nums">{b.berita_masuk}</td>
                      <td className="text-right whitespace-nowrap">
                        {admin && <>
                          <button type="button" className="btn btn-sm" onClick={() => ujiSitus(b.situs_id, b.opd)}>Uji</button>
                          <button type="button" className="btn btn-sm ml-1" onClick={() => toggleSitus(b.situs_id, !b.aktif)}>
                            {b.aktif ? 'Matikan' : 'Aktifkan'}
                          </button>
                        </>}
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      <div className="kartu">
        <h3 className="kartu-judul">Kesehatan sumber <span className="r">hasil pengambilan terakhir</span></h3>
        <div className="tblwrap"><table className="tabel">
          <thead><tr><th>Nama</th><th>Jenis</th><th>Interval</th><th>Terakhir sync</th><th className="text-right">Item</th><th>Status</th></tr></thead>
          <tbody>
            {items.map((s) => (
              <tr key={s.id}>
                <td className="font-medium">{s.nama}</td>
                <td className="uppercase text-xs">{s.jenis}</td>
                <td className="tabular-nums">{s.interval_jam} jam</td>
                <td className="text-xs whitespace-nowrap">{fmtWaktu(s.terakhir_sync)}</td>
                <td className="text-right tabular-nums">{s.jumlah_terakhir}</td>
                <td>{s.aktif ? <span className="chip bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300">aktif</span> : <span className="chip bg-stone-200 dark:bg-stone-700">mati</span>}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      </div>
      {admin && (
        <>
          <div className="kartu">
            <h3 className="kartu-judul">Kelola sumber <span className="r">ubah → simpan; uji menarik tanpa menyimpan berita</span></h3>
            <div className="space-y-2">
              {items.map((s) => (
                <form key={s.id} className="grid md:grid-cols-12 gap-2 items-end border-b border-stone-100 dark:border-stone-800 pb-2" onSubmit={(e) => simpan(e, s.id)}>
                  <label className="md:col-span-3"><span className="label">Nama</span><input name="nama" className="inp" defaultValue={s.nama} /></label>
                  <label className="md:col-span-2"><span className="label">Jenis</span>
                    <select name="jenis" className="inp" defaultValue={s.jenis}><option value="rss">RSS</option><option value="html">HTML</option></select></label>
                  <label className="md:col-span-4"><span className="label">URL</span><input name="url" className="inp" defaultValue={s.url} /></label>
                  <label className="md:col-span-1"><span className="label">Jam</span><input name="interval_jam" type="number" min={1} max={720} className="inp" defaultValue={s.interval_jam} /></label>
                  <label className="md:col-span-1"><span className="label">Status</span>
                    <select name="aktif" className="inp" defaultValue={s.aktif ? '1' : '0'}><option value="1">aktif</option><option value="0">mati</option></select></label>
                  <div className="md:col-span-1 flex gap-1">
                    <button className="btn btn-sm btn-pri">Simpan</button>
                    <button type="button" className="btn btn-sm" onClick={() => uji(s.id)}>Uji</button>
                    <button type="button" className="btn btn-sm" onClick={() => hapus(s.id)} title="Hapus">🗑</button>
                  </div>
                </form>
              ))}
            </div>
          </div>
          <div className="kartu">
            <h3 className="kartu-judul">Tambah sumber baru</h3>
            <form className="grid md:grid-cols-12 gap-2 items-end" onSubmit={(e) => simpan(e)}>
              <label className="md:col-span-3"><span className="label">Nama</span><input name="nama" className="inp" required /></label>
              <label className="md:col-span-2"><span className="label">Jenis</span>
                <select name="jenis" className="inp"><option value="rss">RSS</option><option value="html">HTML</option></select></label>
              <label className="md:col-span-4"><span className="label">URL</span><input name="url" className="inp" required placeholder="https://…" /></label>
              <label className="md:col-span-1"><span className="label">Jam</span><input name="interval_jam" type="number" defaultValue={6} min={1} max={720} className="inp" /></label>
              <input type="hidden" name="aktif" value="1" />
              <div className="md:col-span-2"><button className="btn btn-pri">Tambah sumber</button></div>
            </form>
          </div>
        </>
      )}
      {!admin && <div className="pesan bg-amber-50 text-amber-800 dark:bg-amber-900/30 dark:text-amber-300">Hanya admin yang dapat menambah/mengubah sumber.</div>}
    </div>
  )
}
