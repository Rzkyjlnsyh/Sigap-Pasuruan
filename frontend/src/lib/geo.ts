/** Utilitas bersama peta choropleth Kabupaten Pasuruan (DRY antara MiniPeta & Pemetaan). */
import { api } from '../api/client'
import type { PetaData } from '../api/types'

export interface FiturGeo {
  kecamatan: string
  poligon: [number, number][]
}

interface KecGeo {
  nama: string
  rings?: number[][][]
}

export interface PoligonPeta {
  d: string
  kecamatan: string
  warna: string
  jumlah: number
  negatif: number
  cx: number
  cy: number
}

export const PETA_VIEWBOX = { w: 640, h: 520, pad: 8 } as const

export function muatGeo(signal?: AbortSignal): Promise<FiturGeo[]> {
  return api
    .get<{ kecamatan?: KecGeo[] }>('/api/v1/peta/geojson', { signal })
    .then((raw) =>
      (raw.kecamatan ?? []).map((k) => ({
        kecamatan: k.nama,
        poligon: (k.rings?.[0] ?? [])
          .filter((p) => Array.isArray(p) && p.length >= 2)
          .map((p) => [p[0], p[1]] as [number, number]),
      })),
    )
    .catch(() => [])
}

export function proyeksikanPeta(geo: FiturGeo[], data: PetaData | null): PoligonPeta[] {
  if (!geo.length) return []
  const semua = geo.flatMap((f) => f.poligon)
  if (!semua.length) return []

  let lonMin = Infinity, lonMax = -Infinity, latMin = Infinity, latMax = -Infinity
  for (const [lon, lat] of semua) {
    if (lon < lonMin) lonMin = lon
    if (lon > lonMax) lonMax = lon
    if (lat < latMin) latMin = lat
    if (lat > latMax) latMax = lat
  }

  const { w, h, pad } = PETA_VIEWBOX
  const rentangLon = Math.max(1e-9, lonMax - lonMin)
  const rentangLat = Math.max(1e-9, latMax - latMin)
  const skalaX = (lon: number) => pad + ((lon - lonMin) / rentangLon) * (w - 2 * pad)
  const skalaY = (lat: number) => h - pad - ((lat - latMin) / rentangLat) * (h - 2 * pad)
  const maks = Math.max(1, ...Object.values(data?.per_kecamatan ?? {}).map((v) => v.jumlah))

  const hasil: PoligonPeta[] = []
  for (const f of geo) {
    if (!f.poligon.length) continue
    let sx = 0, sy = 0
    const titik = f.poligon.map(([lon, lat]) => {
      const x = skalaX(lon)
      const y = skalaY(lat)
      sx += x
      sy += y
      return `${x.toFixed(1)},${y.toFixed(1)}`
    })
    const v = data?.per_kecamatan[f.kecamatan]
    const rasio = (v?.jumlah ?? 0) / maks
    const warna = !v
      ? 'var(--sk-map-empty)'
      : rasio > 0.66
        ? 'var(--sk-map-high)'
        : rasio > 0.33
          ? 'var(--sk-map-mid)'
          : 'var(--sk-map-low)'
    hasil.push({
      d: `M${titik.join('L')}Z`,
      kecamatan: f.kecamatan,
      warna,
      jumlah: v?.jumlah ?? 0,
      negatif: v?.negatif ?? 0,
      cx: sx / f.poligon.length,
      cy: sy / f.poligon.length,
    })
  }
  return hasil
}
