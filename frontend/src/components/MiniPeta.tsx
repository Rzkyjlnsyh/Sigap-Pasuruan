/** Mini-peta choropleth (dipakai di Ruang Kendali). Proyeksi equirectangular lokal — tanpa CDN. */
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import type { PetaData } from '../api/types'

interface FiturGeo { kecamatan: string; poligon: [number, number][] }
interface KecGeo { nama: string; rings?: number[][][] }

export function muatGeo(): Promise<FiturGeo[]> {
  return api.get<{ kecamatan?: KecGeo[] }>('/api/v1/peta/geojson').then((raw) =>
    (raw.kecamatan ?? []).map((k) => ({
      kecamatan: k.nama,
      poligon: (k.rings?.[0] ?? []).filter((p) => Array.isArray(p) && p.length >= 2).map((p) => [p[0], p[1]] as [number, number]),
    })),
  ).catch(() => [])
}

export default function MiniPeta({ tinggi = 260 }: { tinggi?: number }) {
  const [geo, setGeo] = useState<FiturGeo[]>([])
  const [data, setData] = useState<PetaData | null>(null)

  useEffect(() => {
    muatGeo().then(setGeo)
    api.get<PetaData>('/api/v1/peta?hari=30').then(setData).catch(() => {})
  }, [])

  const path = (() => {
    if (!geo.length) return []
    const semua = geo.flatMap((f) => f.poligon)
    if (!semua.length) return []
    const lonMin = Math.min(...semua.map((p) => p[0])), lonMax = Math.max(...semua.map((p) => p[0]))
    const latMin = Math.min(...semua.map((p) => p[1])), latMax = Math.max(...semua.map((p) => p[1]))
    const W = 640, H = 520, pad = 8
    const maks = Math.max(1, ...Object.values(data?.per_kecamatan ?? {}).map((v) => v.jumlah))
    return geo.map((f) => {
      if (!f.poligon.length) return null
      const d = 'M' + f.poligon.map((p) =>
        `${(pad + ((p[0] - lonMin) / Math.max(1e-9, lonMax - lonMin)) * (W - 2 * pad)).toFixed(1)},${
          (H - pad - ((p[1] - latMin) / Math.max(1e-9, latMax - latMin)) * (H - 2 * pad)).toFixed(1)}`).join('L') + 'Z'
      const v = data?.per_kecamatan[f.kecamatan]
      const rasio = (v?.jumlah ?? 0) / maks
      const warna = !v ? '#f5f5f4' : rasio > 0.66 ? '#b83a1f' : rasio > 0.33 ? '#e07b57' : '#ffcdbd'
      return { d, kecamatan: f.kecamatan, warna, jumlah: v?.jumlah ?? 0, negatif: v?.negatif ?? 0 }
    }).filter(Boolean) as { d: string; kecamatan: string; warna: string; jumlah: number; negatif: number }[]
  })()

  return (
    <div>
      {path.length ? (
        <Link to="/peta" title="Buka Peta Persebaran">
          <svg viewBox="0 0 640 520" style={{ maxHeight: tinggi }} className="w-full hover:opacity-90 transition">
            {path.map((f) => (
              <path key={f.kecamatan} d={f.d} fill={f.warna} stroke="#a8a29e" strokeWidth={0.6}>
                <title>{f.kecamatan}: {f.jumlah} berita ({f.negatif} negatif)</title>
              </path>
            ))}
          </svg>
        </Link>
      ) : (
        <div className="muat">Peta memuat…</div>
      )}
      <div className="flex gap-4 text-[11px] text-stone-500 flex-wrap mt-1">
        <span className="flex items-center gap-1"><i className="w-3 h-3 inline-block rounded" style={{ background: '#b83a1f' }} />banyak berita</span>
        <span className="flex items-center gap-1"><i className="w-3 h-3 inline-block rounded" style={{ background: '#ffcdbd' }} />sedikit</span>
        <span className="flex items-center gap-1"><i className="w-3 h-3 inline-block rounded border" style={{ background: '#f5f5f4' }} />tak ada</span>
      </div>
    </div>
  )
}
