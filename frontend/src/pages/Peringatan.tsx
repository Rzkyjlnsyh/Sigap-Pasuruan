import { useCallback, useEffect, useState } from 'react'
import { api, fmtWaktu } from '../api/client'
import type { Peringatan as P } from '../api/types'
import { useSesi } from '../App'

const WARNA: Record<string, string> = {
  kritis: 'bg-rose-100 text-rose-800 dark:bg-rose-900/40 dark:text-rose-300',
  tinggi: 'bg-orange-100 text-orange-800 dark:bg-orange-900/40 dark:text-orange-300',
  perhatian: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300',
  info: 'bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-300',
}

export default function Peringatan() {
  const { bolehUbah } = useSesi()
  const [items, setItems] = useState<P[]>([])
  const [belum, setBelum] = useState(0)
  const [filter, setFilter] = useState('semua')
  const [galat, setGalat] = useState('')

  const muat = useCallback(async () => {
    try {
      const j = await api.get<{ items: P[]; belum_dibaca: number }>('/api/v1/peringatan')
      setItems(j.items)
      setBelum(j.belum_dibaca)
    } catch (e) { setGalat((e as Error).message) }
  }, [])
  useEffect(() => { muat() }, [muat])

  async function tandai(pid: number) {
    try {
      await api.post(`/api/v1/peringatan/${pid}`)
      muat()
    } catch (e) { setGalat((e as Error).message) }
  }

  const jenis = Array.from(new Set(items.map((i) => i.jenis)))
  const tampil = items.filter((i) => filter === 'semua' || i.jenis === filter)
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <h1 className="text-lg font-bold">Peringatan {belum > 0 && <span className="chip bg-sigap-600 text-white ml-1">{belum} baru</span>}</h1>
        <button className="btn btn-sm" onClick={() => tandai(0)} disabled={!belum}>Tandai semua dibaca</button>
      </div>
      {galat && <div className="pesan-galat">{galat}</div>}
      <div className="flex gap-1.5 flex-wrap">
        <button className={filter === 'semua' ? 'chip chip-on' : 'chip chip-click'} onClick={() => setFilter('semua')}>Semua</button>
        {jenis.map((j) => <button key={j} className={filter === j ? 'chip chip-on' : 'chip chip-click'} onClick={() => setFilter(j)}>{j}</button>)}
      </div>
      <div className="space-y-2">
        {tampil.map((p) => (
          <div key={p.id} className={`kartu ${p.dibaca ? 'opacity-70' : 'border-l-4 border-l-sigap-500'}`}>
            <div className="flex items-start gap-3">
              <span className={`chip ${WARNA[p.tingkat] ?? WARNA.info}`}>{p.jenis} · {p.tingkat}</span>
              <div className="flex-1 min-w-0">
                <b className="text-sm block">{p.judul}</b>
                <pre className="text-xs whitespace-pre-wrap font-sans text-stone-600 dark:text-stone-400 mt-1">{p.isi}</pre>
                <div className="text-[11px] text-stone-400 mt-1 flex gap-3 flex-wrap">
                  <span>{fmtWaktu(p.dibuat)}</span>
                  <span>kirim: {p.status_kirim ?? '—'}</span>
                  {p.dibaca_oleh && <span>dibaca {p.dibaca_oleh}</span>}
                </div>
              </div>
              <div className="flex flex-col gap-1.5 items-end shrink-0">
                {!p.dibaca && <button className="btn btn-sm" onClick={() => tandai(p.id)}>Tandai dibaca</button>}
                {p.tautan && <a className="btn btn-sm" href={p.tautan} target="_blank" rel="noopener noreferrer">Buka sumber</a>}
              </div>
            </div>
          </div>
        ))}
        {!tampil.length && <div className="muat">Tidak ada peringatan. Agen berjalan otomatis di akhir setiap pipeline.</div>}
      </div>
      {!bolehUbah('peringatan') && null}
      <div className="text-xs text-stone-400">
        Agen: <b>krisis</b> (lonjakan berita/sosmed negatif), <b>kepatuhan</b> (akun OPD tidak posting), <b>pagi</b> (ringkasan harian), <b>kesehatan</b> (sumber & pipeline).
      </div>
    </div>
  )
}
