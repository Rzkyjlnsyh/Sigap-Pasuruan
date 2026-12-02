import { useCallback, useEffect, useState } from 'react'
import { api, fmtWaktu } from '../api/client'
import type { LaporanItem, Ringkasan } from '../api/types'

export default function Laporan() {
  const [items, setItems] = useState<LaporanItem[]>([])
  const [r, setR] = useState<Ringkasan | null>(null)
  const [pesan, setPesan] = useState<{ ok: boolean; teks: string } | null>(null)
  const [jalan, setJalan] = useState(false)

  const muat = useCallback(() => {
    api.get<{ items: LaporanItem[] }>('/api/v1/laporan').then((j) => setItems(j.items)).catch(() => {})
    api.get<Ringkasan>('/api/v1/ringkasan').then(setR).catch(() => {})
  }, [])
  useEffect(() => { muat() }, [muat])

  async function buat(jenis: string) {
    setJalan(true)
    setPesan(null)
    try {
      await api.post('/api/v1/admin/job', { job: 'laporan', jenis, llm: true, semua_sumber: false })
      setPesan({ ok: true, teks: `Laporan ${jenis} sedang dibangun; daftar akan diperbarui.` })
      setTimeout(muat, 4000)
    } catch (e) {
      setPesan({ ok: false, teks: (e as Error).message })
    } finally {
      setJalan(false)
    }
  }

  return (
    <div className="space-y-4">
      <h1 className="text-lg font-bold">Laporan & Ekspor</h1>
      {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}
      <div className="kartu">
        <h3 className="kartu-judul">Laporan PDF berkop <span className="r">kop, nomor dokumen, grafik, metodologi</span></h3>
        <div className="flex gap-2 flex-wrap mb-4">
          {['harian', 'mingguan', 'bulanan'].map((j) => (
            <button key={j} className="btn" disabled={jalan} onClick={() => buat(j)}>Buat laporan {j}</button>
          ))}
        </div>
        <div className="tblwrap"><table className="tabel">
          <thead><tr><th>Jenis</th><th>Periode</th><th>Dibuat</th><th className="text-right">Ukuran</th><th>Oleh</th><th></th></tr></thead>
          <tbody>
            {items.map((l) => (
              <tr key={l.id}>
                <td className="font-medium capitalize">{l.jenis}</td>
                <td>{l.judul}</td>
                <td className="whitespace-nowrap text-xs">{fmtWaktu(l.dibuat)}</td>
                <td className="text-right tabular-nums">{Math.round((l.ukuran || 0) / 1024)} KB</td>
                <td className="text-xs">{l.dibuat_oleh}</td>
                <td><a className="btn btn-sm" href={`/api/v1/laporan/${l.id}/unduh`} target="_blank" rel="noopener noreferrer">Unduh</a></td>
              </tr>
            ))}
          </tbody>
        </table></div>
        {!items.length && <div className="muat">Belum ada laporan.</div>}
      </div>
      <div className="kartu">
        <h3 className="kartu-judul">Unduh data untuk analis</h3>
        <div className="flex gap-2 flex-wrap">
          <a className="btn btn-pri" href="/api/v1/ekspor?format=xlsx&hari=30" onClick={(e) => { e.preventDefault(); api.unduh('/api/v1/ekspor?format=xlsx&hari=30', 'sigap-30hari.xlsx') }}>Unduh Excel (XLSX)</a>
          <a className="btn" href="/api/v1/ekspor?format=csv&hari=30" onClick={(e) => { e.preventDefault(); api.unduh('/api/v1/ekspor?format=csv&hari=30', 'sigap-30hari.csv') }}>Unduh CSV</a>
          <a className="btn" href="/api/v1/ekspor?format=xlsx&hari=90" onClick={(e) => { e.preventDefault(); api.unduh('/api/v1/ekspor?format=xlsx&hari=90', 'sigap-90hari.xlsx') }}>90 hari (XLSX)</a>
        </div>
        <div className="text-xs text-stone-400 mt-2">Lembar Berita (label akhir termasuk koreksi analis), Rekap OPD, dan Catatan. Setiap unduhan tercatat di jejak audit.</div>
      </div>
      <div className="grid lg:grid-cols-2 gap-3">
        <div className="kartu">
          <h3 className="kartu-judul">Jadwal otomatis</h3>
          {r ? (
            <div className="space-y-1.5 text-sm">
              <div className="flex justify-between"><span className="text-stone-500">Pipeline data</span><b>setiap hari {r.jadwal.pipeline} WIB</b></div>
              <div className="flex justify-between"><span className="text-stone-500">Laporan harian</span><b>{r.jadwal.laporan} WIB (otomatis setelah pipeline)</b></div>
              <div className="flex justify-between"><span className="text-stone-500">Sinkronisasi terakhir</span><span className="text-right">{fmtWaktu(r.sinkron.terakhir)} — {r.sinkron.status ?? '—'}</span></div>
              <div className="flex justify-between"><span className="text-stone-500">Sumber aktif</span><b>{r.sumber.filter((s) => s.aktif).length} kanal</b></div>
              <div className="flex justify-between"><span className="text-stone-500">Basis data</span><span>{r.jumlah_total.toLocaleString('id-ID')} berita tersimpan, {r.berlabel_ai.toLocaleString('id-ID')} dinilai AI</span></div>
            </div>
          ) : <div className="muat">Memuat…</div>}
        </div>
        <div className="kartu">
          <h3 className="kartu-judul">Yang perlu dilengkapi manusia</h3>
          <ul className="list-disc pl-5 space-y-1.5 text-sm text-stone-600 dark:text-stone-400">
            <li>Verifikasi manual atas temuan penting sebelum dipakai sebagai dasar tindakan resmi.</li>
            <li>Pengisian alamat/kontak kop &amp; nama penanda tangan laporan — diatur di Pengaturan.</li>
            <li>Penomoran dokumen mengikuti pola penanggung jawab sesuai tata naskah dinas.</li>
            <li>Kanal media sosial (Instagram/Facebook/TikTok/X) baru tercakup bila akses API resminya tersedia.</li>
          </ul>
        </div>
      </div>
    </div>
  )
}
