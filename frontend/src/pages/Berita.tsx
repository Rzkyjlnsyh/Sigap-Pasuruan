import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useSesi } from '../App'
import { api, fmtTanggal, fmtWaktu, KELAS_SENTIMEN } from '../api/client'
import type { Berita, DaftarBerita } from '../api/types'

export default function BeritaHalaman() {
  const [params] = useSearchParams()
  const [data, setData] = useState<DaftarBerita | null>(null)
  const [topik, setTopik] = useState('')
  const [sentimen, setSentimen] = useState('')
  const [q, setQ] = useState(() => params.get('q') ?? '')
  const [qDebounced, setQDebounced] = useState(() => params.get('q') ?? '')
  const [halaman, setHalaman] = useState(1)
  const [daftarTopik, setDaftarTopik] = useState<[string, number][]>([])
  const [wilayah, setWilayah] = useState<string[]>([])
  const [lokasi, setLokasi] = useState('')
  const [pilihId, setPilihId] = useState<number | null>(null)
  const [detail, setDetail] = useState<Berita | null>(null)
  const [pesanPanel, setPesanPanel] = useState<{ ok: boolean; teks: string } | null>(null)
  const [galat, setGalat] = useState('')
  const [refreshTick, setRefreshTick] = useState(0)
  const { bolehUbah } = useSesi()
  const nav = useNavigate()

  // Sinkronkan pencarian dari kotak cari topbar (?q=...)
  useEffect(() => {
    const qUrl = params.get('q') ?? ''
    setQ(qUrl)
    setQDebounced(qUrl)
    setHalaman(1)
  }, [params])

  // Debounce 250ms agar mengetik cepat tidak membanjiri API
  useEffect(() => {
    const id = window.setTimeout(() => setQDebounced(q), 250)
    return () => window.clearTimeout(id)
  }, [q])

  const bukaDetail = useCallback(async (id: number) => {
    setPilihId(id); setDetail(null); setPesanPanel(null)
    try { setDetail(await api.get<Berita>(`/api/v1/berita/${id}`)) } catch (e) { setPesanPanel({ ok: false, teks: (e as Error).message }) }
  }, [])

  // Muat daftar berita dengan AbortController (anti-race-condition)
  useEffect(() => {
    const ac = new AbortController()
    const p = new URLSearchParams({ halaman: String(halaman), per_halaman: '40' })
    if (topik) p.set('topik', topik)
    if (sentimen) p.set('sentimen', sentimen)
    if (lokasi) p.set('lokasi', lokasi)
    if (qDebounced) p.set('q', qDebounced)
    setGalat('')
    api
      .get<DaftarBerita>(`/api/v1/berita?${p}`, { signal: ac.signal })
      .then(setData)
      .catch((e) => {
        if ((e as Error).name !== 'AbortError') setGalat((e as Error).message)
      })
    return () => ac.abort()
  }, [halaman, topik, sentimen, lokasi, qDebounced, refreshTick])

  useEffect(() => {
    const ac = new AbortController()
    api.get<{ per_topik_30: [string, number][] }>('/api/v1/ringkasan', { signal: ac.signal }).then((r) => setDaftarTopik(r.per_topik_30)).catch(() => {})
    api.get<Record<string, unknown>>('/api/v1/wilayah', { signal: ac.signal }).then((w) => setWilayah(Object.keys(w).sort())).catch(() => {})
    return () => ac.abort()
  }, [])

  const halMaks = data ? Math.max(1, Math.ceil(data.total / data.per_halaman)) : 1
  return (
    <div className="space-y-4">
      <h1 className="text-lg font-bold">Pantauan Berita</h1>
      <div className="kartu">
        <div className="flex flex-wrap gap-2 items-center">
          <input className="inp max-w-xs" placeholder="Cari judul, OPD, lokasi…" value={q}
            onChange={(e) => { setQ(e.target.value); setHalaman(1) }} />
          <select className="inp max-w-56" value={topik} onChange={(e) => { setTopik(e.target.value); setHalaman(1) }}>
            <option value="">Semua topik</option>
            {daftarTopik.map(([t]) => <option key={t} value={t}>{t}</option>)}
          </select>
          <div className="flex gap-1">
            {['', 'negatif', 'netral', 'positif'].map((s) => (
              <button key={s} className={`chip ${sentimen === s ? 'chip-on' : 'chip-click'}`}
                onClick={() => { setSentimen(s); setHalaman(1) }}>{s || 'semua'}</button>
            ))}
          </div>
          <select className="inp max-w-44" value={lokasi} onChange={(e) => { setLokasi(e.target.value); setHalaman(1) }} aria-label="Filter wilayah">
            <option value="">Semua wilayah</option>
            {wilayah.map((w) => <option key={w} value={w}>{w}</option>)}
          </select>
          {data && <span className="text-xs text-stone-500 ml-auto">{api && data.total.toLocaleString('id-ID')} berita · hal. {data.halaman}/{halMaks}</span>}
        </div>
      </div>
      {galat && <div className="pesan-galat">{galat}</div>}
      <div className="kartu">
        <div className="tblwrap"><table className="tabel">
          <thead><tr><th>Waktu</th><th>Judul</th><th>Media</th><th>Topik & OPD</th><th>Sentimen</th><th>Lokasi</th><th className="text-right">Skor</th></tr></thead>
          <tbody>
            {data?.items.map((b) => <BarisBerita key={b.id} b={b} onKlik={() => bukaDetail(b.id)} />)}
          </tbody>
        </table></div>
        {!data && <div className="muat">Memuat…</div>}
        {data && !data.items.length && <div className="muat">Tidak ada berita yang cocok dengan filter.</div>}
        {data && data.total > data.per_halaman && (
          <div className="flex justify-between items-center mt-3 text-sm">
            <button className="btn btn-sm" disabled={data.halaman <= 1} onClick={() => setHalaman((h) => h - 1)}>← Sebelumnya</button>
            <span className="text-xs text-stone-500">halaman {data.halaman} dari {halMaks}</span>
            <button className="btn btn-sm" disabled={data.halaman >= halMaks} onClick={() => setHalaman((h) => h + 1)}>Berikutnya →</button>
          </div>
        )}
      </div>
      {pilihId !== null && (
        <PanelTinjauan id={pilihId} detail={detail} pesan={pesanPanel} bolehKoreksi={bolehUbah('koreksi')}
          daftarTopik={daftarTopik.map(([t]) => t)} wilayah={wilayah}
          tutup={() => { setPilihId(null); setDetail(null) }}
          muatUlang={() => { setRefreshTick((n) => n + 1); bukaDetail(pilihId) }}
          keIsu={() => nav('/isu')} />
      )}
    </div>
  )
}

/** Panel detail + Tinjauan analis (koreksi label) — goals video FITUR 02. */
function PanelTinjauan({ id, detail, pesan, bolehKoreksi, daftarTopik, wilayah, tutup, muatUlang, keIsu }: {
  id: number; detail: Berita | null; pesan: { ok: boolean; teks: string } | null; bolehKoreksi: boolean
  daftarTopik: string[]; wilayah: string[]
  tutup: () => void; muatUlang: () => void; keIsu: () => void
}) {
  const [nilai, setNilai] = useState<{ sentimen: string; topik: string; lokasi: string }>({ sentimen: '', topik: '', lokasi: '' })
  const [galatKoreksi, setGalatKoreksi] = useState('')
  useEffect(() => {
    if (detail) setNilai({ sentimen: detail.sentimen, topik: detail.topik, lokasi: detail.lokasi })
  }, [detail])

  async function simpan(mode: 'benar' | 'koreksi') {
    if (!detail) return
    setGalatKoreksi('')
    try {
      for (const medan of ['sentimen', 'topik', 'lokasi'] as const) {
        const v = mode === 'benar' ? String(detail[medan] ?? '') : nilai[medan]
        await api.post('/api/v1/koreksi', { artikel_id: id, medan, nilai: v })
      }
      muatUlang()
    } catch (e) { setGalatKoreksi((e as Error).message) }
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') tutup() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [tutup])

  return (
    <div className="fixed inset-0 z-[var(--z-modal)] flex">
      <div className="flex-1 bg-black/50 backdrop-blur-sm" onClick={tutup} />
      <div className="w-full sm:w-[520px] bg-[var(--sk-card)] text-[var(--sk-fg)] h-full overflow-y-auto border-l border-[var(--sk-line)] p-5 shadow-2xl">
        <div className="flex items-start justify-between gap-2 mb-3">
          <button className="btn btn-sm" onClick={tutup}>Tutup</button>
          {detail?.tautan && <a className="btn btn-sm" href={detail.tautan} target="_blank" rel="noopener noreferrer">Buka sumber asli</a>}
        </div>
        {!detail && <div className="muat">Memuat detail…</div>}
        {detail && (
          <>
            <div className="flex gap-1.5 flex-wrap mb-2">
              <span className={`chip ${KELAS_SENTIMEN[detail.sentimen]}`}>{detail.sentimen}</span>
              <span className="chip bg-stone-100 dark:bg-stone-800">{detail.topik}</span>
              <span className="chip bg-stone-100 dark:bg-stone-800">{detail.opd}</span>
              {detail.lokasi && <span className="chip bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-300">{detail.lokasi} ({detail.presisi})</span>}
              {detail.urgensi ? <span className="chip bg-rose-100 text-rose-800 dark:bg-rose-900/40 dark:text-rose-300">urgensi {detail.urgensi}/5</span> : null}
              {detail.krisis ? <span className="chip bg-rose-600 text-white">berpotensi krisis</span> : null}
              {detail.target && <span className="chip bg-stone-100 dark:bg-stone-800">target: {detail.target}</span>}
            </div>
            <h2 className="text-lg font-bold leading-snug">{detail.judul}</h2>
            <div className="text-xs text-stone-500 mt-1">
              {detail.media} · {fmtWaktu(detail.terbit) || fmtTanggal(detail.tanggal)}
              {detail.lokasi_bukti ? ` · pemicu lokasi: ${detail.lokasi_bukti}` : ''}
            </div>
            {detail.ringkas && <p className="text-sm mt-3">{detail.ringkas}</p>}
            {detail.ringkas_ai
              ? <div className="pesan bg-emerald-50 text-emerald-900 dark:bg-emerald-900/20 dark:text-emerald-300 mt-3"><b>Ringkasan AI:</b> {detail.ringkas_ai}{detail.alasan_ai ? ` — ${detail.alasan_ai}` : ''}</div>
              : <div className="pesan bg-stone-100 dark:bg-stone-800 mt-3">Ringkasan AI belum dinilai — baru leksikon kata kunci (skor {detail.skor}).</div>}
            {detail.dikoreksi?.length ? <div className="text-[11px] text-sky-700 dark:text-sky-300 mt-1">sudah dikoreksi analis: {detail.dikoreksi.join(', ')}</div> : null}

            <h3 className="kartu-judul mt-5">Tinjauan analis <span className="r">{bolehKoreksi ? '' : 'hanya admin/analis'}</span></h3>
            {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}
            {galatKoreksi && <div className="pesan-galat">{galatKoreksi}</div>}
            {bolehKoreksi ? (
              <div className="space-y-2">
                {([['sentimen', ['positif', 'netral', 'negatif']], ['topik', [...daftarTopik, 'Lain-lain / belum terklasifikasi']], ['lokasi', wilayah]] as const).map(([medan, opsi]) => (
                  <label key={medan} className="block text-xs">
                    <span className="label capitalize">{medan}</span>
                    <select className="inp" value={nilai[medan]} onChange={(e) => setNilai({ ...nilai, [medan]: e.target.value })}>
                      {medan === 'lokasi' && <option value="">— tanpa lokasi —</option>}
                      {opsi.map((o) => <option key={o} value={o}>{o || '—'}</option>)}
                    </select>
                  </label>
                ))}
                <div className="flex gap-2 pt-1">
                  <button className="btn btn-pri" onClick={() => simpan('koreksi')}>Simpan koreksi</button>
                  <button className="btn" onClick={() => simpan('benar')} title="Konfirmasi label mesin saat ini (masuk hitungan akurasi)">Label benar</button>
                </div>
                <button className="btn btn-sm mt-2" onClick={keIsu}>Tindak lanjuti topik ini →</button>
                <p className="text-[11px] text-stone-400">Koreksi tersimpan sebagai data akurasi model dan langsung dipakai dasbor, laporan &amp; agen.</p>
              </div>
            ) : (
              <div className="text-xs text-stone-400">Hanya admin atau analis yang dapat mengoreksi label.</div>
            )}
          </>
        )}
      </div>
    </div>
  )
}

function BarisBerita({ b, onKlik }: { b: Berita; onKlik: () => void }) {
  return (
    <tr className="cursor-pointer" onClick={onKlik}>
      <td className="whitespace-nowrap text-xs">{fmtTanggal(b.tanggal)}</td>
      <td className="max-w-lg">
        <a className="font-medium hover:underline" href={b.tautan || '#'} target="_blank" rel="noopener noreferrer">{b.judul}</a>
        {b.ringkas_ai && <div className="text-[11px] text-stone-500 mt-0.5 line-clamp-2">{b.ringkas_ai}</div>}
        <div className="text-[11px] text-stone-400 mt-0.5 flex gap-2 flex-wrap">
          {b.urgensi ? <span>urgensi {b.urgensi}/5</span> : null}
          {b.krisis ? <span className="text-rose-700 dark:text-rose-300 font-semibold">berpotensi krisis</span> : null}
          {b.berlabel_ai ? <span>label AI</span> : <span>label leksikon</span>}
          {b.dikoreksi?.length ? <span className="text-sky-700 dark:text-sky-300">dikoreksi analis ({b.dikoreksi.join(', ')})</span> : null}
        </div>
      </td>
      <td className="text-xs whitespace-nowrap">{b.media}</td>
      <td className="text-xs"><div className="font-medium">{b.topik}</div><div className="text-stone-500">{b.opd}</div></td>
      <td><span className={`chip ${KELAS_SENTIMEN[b.sentimen]}`}>{b.sentimen}</span></td>
      <td className="text-xs whitespace-nowrap">{b.lokasi ? `${b.lokasi} (${b.presisi})` : '—'}</td>
      <td className="text-right tabular-nums text-xs">{b.skor}</td>
    </tr>
  )
}
