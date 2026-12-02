import { useEffect, useMemo, useState } from 'react'
import { api, fmtWaktu } from '../api/client'
import type { RatingOpd } from '../api/types'

const NILAI_KELAS: Record<string, string> = {
  A: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300',
  B: 'bg-lime-100 text-lime-800 dark:bg-lime-900/40 dark:text-lime-300',
  C: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300',
  D: 'bg-orange-100 text-orange-800 dark:bg-orange-900/40 dark:text-orange-300',
  E: 'bg-rose-100 text-rose-800 dark:bg-rose-900/40 dark:text-rose-300',
}

export default function RatingSosmed() {
  const [r, setR] = useState<RatingOpd | null>(null)
  const [galat, setGalat] = useState('')
  const [cari, setCari] = useState('')
  const [hanyaBernilai, setHanyaBernilai] = useState(false)
  const [urut, setUrut] = useState('skor:turun')
  useEffect(() => {
    api.get<RatingOpd>('/api/v1/opd').then(setR).catch((e) => setGalat((e as Error).message))
  }, [])

  const daftar = useMemo(() => {
    if (!r) return []
    let d = r.opd.filter((o) => (!hanyaBernilai || o.skor != null) &&
      (!cari || o.nama.toLowerCase().includes(cari.toLowerCase())))
    const arah = urut.split(':')
    d = [...d].sort((a, b) => {
      if (arah[0] === 'skor') {
        const sa = a.skor ?? -1, sb = b.skor ?? -1
        return arah[1] === 'turun' ? sb - sa : sa - sb
      }
      return arah[1] === 'naik' ? a.nama.localeCompare(b.nama) : b.nama.localeCompare(a.nama)
    })
    return d
  }, [r, cari, hanyaBernilai, urut])

  if (galat) return <div className="pesan-galat">{galat}</div>
  if (!r) return <div className="muat">Memuat rating…</div>
  const ternilai = r.opd.filter((o) => o.skor != null).length
  return (
    <div className="space-y-4">
      <h1 className="text-lg font-bold">Rating Sosmed OPD</h1>
      <div className="pesan bg-sky-50 text-sky-900 dark:bg-sky-900/20 dark:text-sky-300">
        Skor hanya dihitung dari akun yang datanya <b>benar-benar terbaca</b>. Akun tanpa data tampil "—" (bukan nol) dan tidak ikut rata-rata.
        Kemampuan per platform: YouTube lengkap, TikTok parsial, Instagram rawan diblokir, Facebook & X butuh login (belum dinilai).
      </div>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="kartu"><div className="kpi-l">OPD aktif</div><div className="kpi-v">{r.opd.length}</div></div>
        <div className="kartu"><div className="kpi-l">Sudah ternilai</div><div className="kpi-v">{ternilai}</div></div>
        <div className="kartu"><div className="kpi-l">Belum terbaca</div><div className="kpi-v">{r.opd.filter((o) => o.jumlah_akun && o.skor == null).length}</div></div>
        <div className="kartu"><div className="kpi-l">Target posting/30 hari</div><div className="kpi-v">{r.target_posting_30h}</div></div>
      </div>
      <div className="kartu">
        <div className="flex flex-wrap gap-2 items-center mb-3">
          <input className="inp max-w-xs" placeholder="Cari OPD…" value={cari} onChange={(e) => setCari(e.target.value)} />
          <select className="inp max-w-52" value={urut} onChange={(e) => setUrut(e.target.value)}>
            <option value="skor:turun">Skor tertinggi dulu</option>
            <option value="skor:naik">Skor terendah dulu</option>
            <option value="nama:naik">Nama A → Z</option>
            <option value="nama:turun">Nama Z → A</option>
          </select>
          <label className="text-xs flex items-center gap-1.5">
            <input type="checkbox" checked={hanyaBernilai} onChange={(e) => setHanyaBernilai(e.target.checked)} /> hanya yang bernilai
          </label>
          <span className="text-xs text-stone-400 ml-auto">dihitung {fmtWaktu(r.dibuat)}</span>
        </div>
        <div className="tblwrap"><table className="tabel">
          <thead><tr><th>#</th><th>OPD</th><th>Nilai</th><th className="text-right">Skor</th><th className="text-right">Akun</th><th className="text-right">Posting 30h</th><th>Keterangan</th></tr></thead>
          <tbody>
            {daftar.map((o) => (
              <tr key={o.opd_id}>
                <td className="tabular-nums text-stone-400">{o.peringkat ?? '—'}</td>
                <td className="font-medium max-w-72 truncate" title={o.nama}>
                  {o.nama}
                  {o.sebagian && <span className="chip bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300 ml-1">parsial</span>}
                </td>
                <td>{o.nilai !== '—' ? <span className={`chip ${NILAI_KELAS[o.nilai]}`}>{o.nilai}</span> : <span className="text-stone-400">—</span>}</td>
                <td className="text-right tabular-nums font-semibold">{o.skor ?? '—'}</td>
                <td className="text-right tabular-nums">{o.akun_bernilai}/{o.jumlah_akun}</td>
                <td className="text-right tabular-nums">{o.posting_30h ?? '—'}</td>
                <td className="text-xs text-stone-500 max-w-72">{o.keterangan}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
        <div className="text-[11px] text-stone-400 mt-3">{r.metode}</div>
      </div>
    </div>
  )
}
