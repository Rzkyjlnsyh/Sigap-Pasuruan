import { useCallback, useEffect, useState } from 'react'
import { api, fmtTanggal, KELAS_SENTIMEN } from '../api/client'
import type { PantauanSosmed as Data } from '../api/types'

export default function PantauanSosmed() {
  const [data, setData] = useState<Data | null>(null)
  const [hari, setHari] = useState(7)
  const [plat, setPlat] = useState('')
  const [galat, setGalat] = useState('')

  const muat = useCallback(async () => {
    try { setData(await api.get<Data>(`/api/v1/sosmed?hari=${hari}`)) } catch (e) { setGalat((e as Error).message) }
  }, [hari])
  useEffect(() => { muat() }, [muat])

  if (galat) return <div className="pesan-galat">{galat}</div>
  if (!data) return <div className="muat">Memuat…</div>
  const r = data.ringkasan
  const items = data.items.filter((i) => !plat || i.platform === plat)
  const platform = Array.from(new Set(data.items.map((i) => i.platform)))
  return (
    <div className="space-y-4">
      <h1 className="text-lg font-bold">Pantauan Sosmed</h1>
      <div className="pesan bg-sky-50 text-sky-900 dark:bg-sky-900/20 dark:text-sky-300">
        {data.lembar_aktif
          ? `Data dari lembar pengumpul eksternal + YouTube. Sinkron terakhir ${data.lembar_terakhir || '—'}.`
          : 'Lembar pengumpul eksternal belum disambungkan — konten hanya dari YouTube (bila kunci API diatur).'}
        {' '}Nama akun warga disamarkan; sebutan @akun dalam teks disensor.
      </div>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="kartu"><div className="kpi-l">Konten {hari} hari</div><div className="kpi-v">{r.total.toLocaleString('id-ID')}</div></div>
        <div className="kartu"><div className="kpi-l">Total interaksi</div><div className="kpi-v">{r.interaksi.toLocaleString('id-ID')}</div></div>
        <div className="kartu"><div className="kpi-l">Komentar warga</div><div className="kpi-v">{data.komentar.length.toLocaleString('id-ID')}</div></div>
        <div className="kartu"><div className="kpi-l">Komentar negatif</div><div className="kpi-v text-rose-700 dark:text-rose-400">{r.komentar_negatif.toLocaleString('id-ID')}</div></div>
      </div>
      <div className="kartu">
        <div className="flex flex-wrap gap-2 items-center">
          <div className="flex gap-1 flex-wrap">
            <button className={plat === '' ? 'chip chip-on' : 'chip chip-click'} onClick={() => setPlat('')}>semua</button>
            {platform.map((p) => <button key={p} className={plat === p ? 'chip chip-on' : 'chip chip-click'} onClick={() => setPlat(p)}>{p}</button>)}
          </div>
          <select className="inp max-w-40 ml-auto" value={hari} onChange={(e) => setHari(+e.target.value)}>
            {[1, 3, 7, 30].map((h) => <option key={h} value={h}>{h} hari</option>)}
          </select>
        </div>
      </div>
      <div className="kartu">
        <h3 className="kartu-judul">Posting <span className="r">{items.length} konten</span></h3>
        <div className="tblwrap"><table className="tabel">
          <thead><tr><th>Waktu</th><th>Akun</th><th>Konten</th><th>Platform</th><th>Sentimen</th><th className="text-right">Interaksi</th></tr></thead>
          <tbody>
            {items.map((i) => {
              const warga = i.jenis_akun === 'warga'
              const interaksi = (i.suka || 0) + (i.komentar || 0) + (i.bagikan || 0)
              return (
                <tr key={i.id}>
                  <td className="whitespace-nowrap text-xs">{fmtTanggal(i.waktu)}</td>
                  <td className="text-xs max-w-36 truncate" title={i.nama_tampil ?? i.akun ?? ''}>
                    {warga ? <span className="italic">akun warga (disamarkan)</span> : (i.akun || i.nama_tampil || '—')}
                    {i.jenis_akun === 'resmi_opd' && <span className="chip bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300 ml-1">resmi</span>}
                  </td>
                  <td className="max-w-lg">
                    <div className="text-sm line-clamp-2">{i.teks || <i className="text-stone-400">(tanpa teks)</i>}</div>
                    <div className="text-[11px] text-stone-400">{i.jenis_konten}{i.topik ? ` · ${i.topik}` : ''}{i.lokasi_tag ? ` · ${i.lokasi_tag}` : ''}</div>
                  </td>
                  <td className="text-xs">{i.platform}</td>
                  <td>{i.sentimen ? <span className={`chip ${KELAS_SENTIMEN[i.sentimen]}`}>{i.sentimen}</span> : '—'}</td>
                  <td className="text-right tabular-nums text-xs">{interaksi.toLocaleString('id-ID')}{i.tayang ? <div className="text-stone-400">{i.tayang.toLocaleString('id-ID')} tayang</div> : null}</td>
                </tr>
              )
            })}
          </tbody>
        </table></div>
        {!items.length && <div className="muat">Belum ada konten pada periode ini.</div>}
      </div>
      <div className="kartu">
        <h3 className="kartu-judul">Komentar warga <span className="r">{data.komentar.length}</span></h3>
        <div className="space-y-2">
          {data.komentar.slice(0, 30).map((k, i) => (
            <div key={i} className="text-sm border-l-2 border-stone-200 dark:border-stone-700 pl-3">
              <span className={`chip ${k.sentimen ? KELAS_SENTIMEN[k.sentimen] : ''} mr-2`}>{k.sentimen ?? 'netral'}</span>
              <span className="text-stone-400 text-[11px]">{k.platform} · {fmtTanggal(k.waktu)}</span>
              <div>{k.teks}</div>
            </div>
          ))}
          {!data.komentar.length && <div className="muat">Belum ada komentar pada periode ini.</div>}
        </div>
      </div>
    </div>
  )
}
