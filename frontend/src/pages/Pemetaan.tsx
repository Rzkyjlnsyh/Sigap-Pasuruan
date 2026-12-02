import { useEffect, useMemo, useState } from 'react'
import { api, fmtTanggal, KELAS_SENTIMEN } from '../api/client'
import type { PetaData, Berita } from '../api/types'

interface FiturGeo { kecamatan: string; poligon: [number, number][] }

/** Muat GeoJSON lokal (tanpa CDN) dan proyeksikan equirectangular ke SVG.
 * Format berkas (hasil siapkan_geo): { kecamatan: [{ nama, rings: [[ [lon,lat], ... ]] }] }. */
interface KecGeo { nama: string; rings?: number[][][] }

function muatGeo(): Promise<FiturGeo[]> {
  return api.get<{ kecamatan?: KecGeo[] }>('/api/v1/peta/geojson').then((raw) =>
    (raw.kecamatan ?? []).map((k) => ({
      kecamatan: k.nama,
      poligon: (k.rings?.[0] ?? []).filter((p) => Array.isArray(p) && p.length >= 2).map((p) => [p[0], p[1]] as [number, number]),
    })),
  ).catch(() => [])
}

export default function Pemetaan() {
  const [data, setData] = useState<PetaData | null>(null)
  const [geo, setGeo] = useState<FiturGeo[]>([])
  const [pilih, setPilih] = useState<string>('')
  const [galat, setGalat] = useState('')

  useEffect(() => {
    muatGeo().then(setGeo)
    api.get<PetaData>('/api/v1/peta?hari=30').then(setData).catch((e) => setGalat((e as Error).message))
  }, [])

  const path = useMemo(() => {
    if (!geo.length) return []
    const semua = geo.flatMap((f) => f.poligon)
    if (!semua.length) return []
    const lonMin = Math.min(...semua.map((p) => p[0])), lonMax = Math.max(...semua.map((p) => p[0]))
    const latMin = Math.min(...semua.map((p) => p[1])), latMax = Math.max(...semua.map((p) => p[1]))
    const W = 640, H = 520, pad = 8
    const skalaX = (lon: number) => pad + ((lon - lonMin) / Math.max(1e-9, lonMax - lonMin)) * (W - 2 * pad)
    const skalaY = (lat: number) => H - pad - ((lat - latMin) / Math.max(1e-9, latMax - latMin)) * (H - 2 * pad)
    const maks = Math.max(1, ...Object.values(data?.per_kecamatan ?? {}).map((v) => v.jumlah))
    return geo.map((f) => {
      if (!f.poligon.length) return null
      const d = 'M' + f.poligon.map((p) => `${skalaX(p[0]).toFixed(1)},${skalaY(p[1]).toFixed(1)}`).join('L') + 'Z'
      const v = data?.per_kecamatan[f.kecamatan]
      const rasio = (v?.jumlah ?? 0) / maks
      const warna = !v ? '#f5f5f4' : rasio > 0.66 ? '#b83a1f' : rasio > 0.33 ? '#e07b57' : '#ffcdbd'
      return { d, kecamatan: f.kecamatan, warna, negatif: v?.negatif ?? 0, jumlah: v?.jumlah ?? 0 }
    }).filter(Boolean) as { d: string; kecamatan: string; warna: string; negatif: number; jumlah: number }[]
  }, [geo, data])

  if (galat) return <div className="pesan-galat">{galat}</div>
  if (!data) return <div className="muat">Memuat peta…</div>
  const berlokasi = pilih ? data.berlokasi.filter((b) => b.lokasi === pilih) : data.berlokasi
  return (
    <div className="space-y-4">
      <h1 className="text-lg font-bold">Peta Persebaran <span className="text-sm font-normal text-stone-500">30 hari</span></h1>
      <div className="grid lg:grid-cols-3 gap-3">
        <div className="kartu lg:col-span-2">
          <h3 className="kartu-judul">Sebaran isu per kecamatan <span className="r">klik wilayah untuk menyaring</span></h3>
          {path.length ? (
            <svg viewBox="0 0 640 520" className="w-full max-w-2xl mx-auto">
              {path.map((f) => (
                <path key={f.kecamatan} d={f.d} fill={f.warna} stroke={pilih === f.kecamatan ? '#f4502a' : '#a8a29e'}
                  strokeWidth={pilih === f.kecamatan ? 2 : 0.6} onClick={() => setPilih(pilih === f.kecamatan ? '' : f.kecamatan)}
                  className="cursor-pointer hover:opacity-80">
                  <title>{f.kecamatan}: {f.jumlah} berita ({f.negatif} negatif)</title>
                </path>
              ))}
              {path.filter((f) => f.negatif > 0).map((f) => {
                const semua = geo.find((g) => g.kecamatan === f.kecamatan)?.poligon ?? []
                if (!semua.length) return null
                const cx = semua.reduce((a, p) => a + p[0], 0) / semua.length
                const cy = semua.reduce((a, p) => a + p[1], 0) / semua.length
                const lonMin = Math.min(...geo.flatMap((g) => g.poligon.map((p) => p[0])))
                const lonMax = Math.max(...geo.flatMap((g) => g.poligon.map((p) => p[0])))
                const latMin = Math.min(...geo.flatMap((g) => g.poligon.map((p) => p[1])))
                const latMax = Math.max(...geo.flatMap((g) => g.poligon.map((p) => p[1])))
                const x = 8 + ((cx - lonMin) / Math.max(1e-9, lonMax - lonMin)) * 624
                const y = 512 - ((cy - latMin) / Math.max(1e-9, latMax - latMin)) * 504
                return <circle key={f.kecamatan} cx={x} cy={y} r={3.2} fill="#111" />
              })}
            </svg>
          ) : <div className="muat">Berkas peta belum tersedia — jalankan scripts/prepare_data.py.</div>}
          <div className="flex gap-4 text-xs text-stone-500 flex-wrap mt-2">
            <span className="flex items-center gap-1"><i className="w-3 h-3 inline-block rounded" style={{ background: '#b83a1f' }} />banyak</span>
            <span className="flex items-center gap-1"><i className="w-3 h-3 inline-block rounded" style={{ background: '#ffcdbd' }} />sedikit</span>
            <span className="flex items-center gap-1"><i className="w-3 h-3 inline-block rounded border" style={{ background: '#f5f5f4' }} />tak ada berita</span>
            <span className="flex items-center gap-1"><i className="w-2.5 h-2.5 inline-block rounded-full bg-black" />ada berita negatif</span>
          </div>
          <div className="text-[11px] text-stone-400 mt-2">
            Batas wilayah indikatif (BPS/Mendagri, MIT; garis pantai OpenStreetMap, ODbL) — bukan acuan penetapan batas resmi.
          </div>
        </div>
        <div className="kartu">
          <h3 className="kartu-judul">Presisi lokasi <span className="r">keyakinan pemetaan</span></h3>
          <div className="space-y-1.5 text-sm">
            {['T1', 'T2', 'T3', 'T4'].map((t) => (
              <div key={t} className="flex justify-between border-b border-stone-100 dark:border-stone-800 pb-1">
                <span><b>{t}</b> — {t === 'T1' ? 'titik/POI' : t === 'T2' ? 'desa/kelurahan' : t === 'T3' ? 'kecamatan' : 'kabupaten (belum pasti)'}</span>
                <b className="tabular-nums">{data.presisi[t] ?? 0}</b>
              </div>
            ))}
          </div>
          {pilih && <div className="pesan-ok mt-3">Saringan aktif: {pilih} — <button className="underline" onClick={() => setPilih('')}>hapus</button></div>}
        </div>
      </div>
      <div className="kartu">
        <h3 className="kartu-judul">Berita ber-lokasi {pilih && <span className="r">di {pilih}</span>}</h3>
        <div className="tblwrap"><table className="tabel">
          <thead><tr><th>Tanggal</th><th>Judul</th><th>Media</th><th>Sentimen</th><th>Lokasi</th></tr></thead>
          <tbody>{berlokasi.slice(0, 40).map((b) => <Baris key={b.id} b={b} />)}</tbody>
        </table></div>
        {!berlokasi.length && <div className="muat">Belum ada berita terpetakan pada periode ini.</div>}
      </div>
      <div className="kartu">
        <h3 className="kartu-judul">Antrean keputusan analis — lokasi belum jelas (T4) <span className="r">{data.antrean_t4.length}</span></h3>
        <div className="tblwrap"><table className="tabel">
          <thead><tr><th>Tanggal</th><th>Judul</th><th>Media</th><th>Sentimen</th></tr></thead>
          <tbody>{data.antrean_t4.slice(0, 30).map((b) => <Baris key={b.id} b={b} singkat />)}</tbody>
        </table></div>
        {!data.antrean_t4.length && <div className="muat">Tidak ada antrean T4 — semua berita terpetakan atau tanpa sebutan lokasi.</div>}
      </div>
    </div>
  )
}

function Baris({ b, singkat }: { b: Berita; singkat?: boolean }) {
  return (
    <tr>
      <td className="whitespace-nowrap text-xs">{fmtTanggal(b.tanggal)}</td>
      <td className="max-w-lg"><a className="hover:underline" href={b.tautan || '#'} target="_blank" rel="noopener noreferrer">{b.judul}</a></td>
      <td className="text-xs whitespace-nowrap">{b.media}</td>
      {!singkat && <td className="text-xs">{b.lokasi ? `${b.lokasi} (${b.presisi})` : '—'}</td>}
      <td><span className={`chip ${KELAS_SENTIMEN[b.sentimen]}`}>{b.sentimen}</span></td>
    </tr>
  )
}
