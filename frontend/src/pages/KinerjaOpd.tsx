import { useEffect, useState } from 'react'
import { api, fmtAngka, fmtTanggal } from '../api/client'

interface Rekap { opd: string; n: number; neg: number; pos: number; kritis: number; terakhir: string; persen_negatif: number }

export default function KinerjaOpd() {
  const [items, setItems] = useState<Rekap[]>([])
  const [hari, setHari] = useState(30)
  const [galat, setGalat] = useState('')
  useEffect(() => {
    api.get<{ items: Rekap[] }>(`/api/v1/opd/rekap?hari=${hari}`).then((j) => setItems(j.items)).catch((e) => setGalat((e as Error).message))
  }, [hari])
  const maks = Math.max(1, ...items.map((i) => i.n))
  return (
    <div className="space-y-4">
      <h1 className="text-lg font-bold">Kinerja OPD <span className="text-sm font-normal text-stone-500">sorotan pemberitaan</span></h1>
      <div className="pesan bg-amber-50 text-amber-900 dark:bg-amber-900/20 dark:text-amber-300">
        Angka di halaman ini adalah <b>sorotan pemberitaan</b> per OPD hasil pemetaan topik otomatis — dapat dikoreksi analis.
        Ini <b>bukan</b> penilaian kinerja resmi individu maupun OPD.
      </div>
      {galat && <div className="pesan-galat">{galat}</div>}
      <div className="kartu">
        <div className="flex items-center justify-between flex-wrap gap-2 mb-2">
          <h3 className="kartu-judul mb-0">Rekap per OPD</h3>
          <select className="inp max-w-36" value={hari} onChange={(e) => setHari(+e.target.value)}>
            {[7, 30, 90].map((h) => <option key={h} value={h}>{h} hari</option>)}
          </select>
        </div>
        <div className="tblwrap"><table className="tabel">
          <thead><tr>
            <th>OPD penanggung jawab</th><th className="text-right">Berita</th><th className="text-right">Negatif</th>
            <th className="text-right">Positif</th><th className="text-right">Kritis</th><th>Porsi</th><th className="text-right">% negatif</th><th>Terakhir</th>
          </tr></thead>
          <tbody>
            {items.map((i) => (
              <tr key={i.opd}>
                <td className="font-medium">{i.opd}</td>
                <td className="text-right tabular-nums">{fmtAngka(i.n)}</td>
                <td className="text-right tabular-nums text-rose-700 dark:text-rose-300 font-medium">{fmtAngka(i.neg)}</td>
                <td className="text-right tabular-nums text-emerald-700 dark:text-emerald-300 font-medium">{fmtAngka(i.pos)}</td>
                <td className="text-right tabular-nums">{fmtAngka(i.kritis)}</td>
                <td><div className="h-1.5 bg-stone-100 dark:bg-stone-800 rounded-full min-w-24"><div className="h-full bg-sigap-500 rounded-full" style={{ width: `${(i.n / maks) * 100}%` }} /></div></td>
                <td className="text-right tabular-nums">{i.persen_negatif}%</td>
                <td className="text-xs whitespace-nowrap">{fmtTanggal(i.terakhir)}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
        {!items.length && <div className="muat">Belum ada data pemberitaan pada periode ini.</div>}
      </div>
    </div>
  )
}
