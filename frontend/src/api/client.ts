/**
 * Klien API SIGAP — sesi kuki HttpOnly + CSRF header + anti-race-condition (AbortSignal),
 * deduplikasi permintaan in-flight, caching TTL ringan untuk data semi-statis,
 * serta penanganan terpusat untuk 401 (sesi berakhir) & 429 (rate limit).
 */

/** Akar aplikasi (mis. "/baru") — mengikuti `base` Vite agar bisa dipasang di sub-path. */
const AKAR = (import.meta.env.BASE_URL || '/').replace(/\/$/, '')

export class GalatAPI extends Error {
  status: number
  constructor(status: number, pesan: string) {
    super(pesan)
    this.status = status
  }
}

export interface OpsiAmbil {
  signal?: AbortSignal
  /** Lama cache memori dalam milidetik (0 = tanpa cache). */
  cacheMs?: number
}

/** TTL bawaan (ms) untuk endpoint baca yang jarang berubah. */
const TTL_BAWAAN: Record<string, number> = {
  '/api/v1/peta/geojson': 10 * 60_000,
  '/api/v1/wilayah': 10 * 60_000,
  '/api/v1/lisensi': 5 * 60_000,
  '/api/v1/nav-badges': 30_000,
}

const cacheBaca = new Map<string, { data: unknown; kadaluarsa: number }>()
const sedangJalan = new Map<string, Promise<unknown>>()
const batasEntriCache = 60
let pendengarSesiHabis: (() => void) | null = null

export function daftarkanSesiHabis(fn: (() => void) | null): void {
  pendengarSesiHabis = fn
}

export function bersihkanCacheApi(prefiks?: string): void {
  if (!prefiks) {
    cacheBaca.clear()
    return
  }
  for (const k of cacheBaca.keys()) {
    if (k.startsWith(prefiks)) cacheBaca.delete(k)
  }
}

function simpanCache(kunci: string, data: unknown, ttlMs: number): void {
  if (ttlMs <= 0) return
  if (cacheBaca.size >= batasEntriCache) {
    const pertama = cacheBaca.keys().next().value
    if (pertama !== undefined) cacheBaca.delete(pertama)
  }
  cacheBaca.set(kunci, { data, kadaluarsa: Date.now() + ttlMs })
}

async function minta<T>(jalan: string, opsi: RequestInit = {}): Promise<T> {
  const tulis = Boolean(opsi.method && opsi.method !== 'GET')
  const headers = new Headers(opsi.headers)
  if (opsi.body) headers.set('Content-Type', 'application/json')
  if (tulis) headers.set('X-Sigap-CSRF', '1')

  const r = await fetch(AKAR + jalan, { ...opsi, headers, credentials: 'same-origin' })
  if (!r.ok) {
    let pesan =
      r.status === 429
        ? 'Terlalu banyak permintaan. Mohon tunggu beberapa detik lalu coba lagi.'
        : `HTTP ${r.status}`
    try {
      const j = await r.json()
      if (j && typeof j.galat === 'string') pesan = j.galat
    } catch { /* balasan bukan JSON — pakai pesan baku */ }
    if (r.status === 401 && !jalan.startsWith('/api/v1/auth/')) {
      bersihkanCacheApi()
      pendengarSesiHabis?.()
    }
    throw new GalatAPI(r.status, pesan)
  }
  if (tulis) {
    // Setiap mutasi membersihkan cache baca agar UI selalu mencerminkan state terbaru
    bersihkanCacheApi()
  }
  if (r.status === 204) return undefined as T
  const jenis = r.headers.get('content-type') || ''
  if (jenis.includes('application/json')) return r.json() as Promise<T>
  return r as unknown as T
}

export const api = {
  get: <T>(jalan: string, opsi?: OpsiAmbil): Promise<T> => {
    const ttl = opsi?.cacheMs ?? TTL_BAWAAN[jalan] ?? 0
    if (ttl > 0) {
      const tersimpan = cacheBaca.get(jalan)
      if (tersimpan && tersimpan.kadaluarsa > Date.now()) {
        return Promise.resolve(tersimpan.data as T)
      }
    }

    // Deduplikasi permintaan in-flight hanya bila pemanggil tidak mengirim AbortSignal khusus
    if (!opsi?.signal) {
      const aktif = sedangJalan.get(jalan)
      if (aktif) return aktif as Promise<T>
      const janji = minta<T>(jalan)
        .then((hasil) => {
          simpanCache(jalan, hasil, ttl)
          return hasil
        })
        .finally(() => {
          sedangJalan.delete(jalan)
        })
      sedangJalan.set(jalan, janji)
      return janji
    }

    return minta<T>(jalan, { signal: opsi.signal }).then((hasil) => {
      simpanCache(jalan, hasil, ttl)
      return hasil
    })
  },
  post: <T>(jalan: string, badan?: unknown, signal?: AbortSignal) =>
    minta<T>(jalan, {
      method: 'POST',
      body: badan === undefined ? undefined : JSON.stringify(badan),
      signal,
    }),
  patch: <T>(jalan: string, badan?: unknown, signal?: AbortSignal) =>
    minta<T>(jalan, {
      method: 'PATCH',
      body: badan === undefined ? undefined : JSON.stringify(badan),
      signal,
    }),
  delete: <T>(jalan: string, signal?: AbortSignal) =>
    minta<T>(jalan, { method: 'DELETE', signal }),
  unduh: async (jalan: string, namaBerkas: string) => {
    const r = await fetch(AKAR + jalan, { credentials: 'same-origin' })
    if (!r.ok) throw new GalatAPI(r.status, `Unduhan gagal (HTTP ${r.status})`)
    const blob = await r.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = namaBerkas
    a.click()
    URL.revokeObjectURL(url)
  },
}

export const nf = new Intl.NumberFormat('id-ID')
export const fmtAngka = (n: number | null | undefined) => (n == null ? '—' : nf.format(n))
export const fmtDesimal = (v: number | null | undefined) =>
  v == null ? '—' : new Intl.NumberFormat('id-ID', { maximumFractionDigits: 1 }).format(v)
const BULAN = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des']
export const fmtTanggal = (iso: string | null | undefined) => {
  if (!iso) return '—'
  const d = new Date(iso.length <= 10 ? iso + 'T00:00:00+07:00' : iso)
  if (isNaN(d.getTime())) return iso
  return `${d.getDate()} ${BULAN[d.getMonth()]} ${d.getFullYear()}`
}
export const fmtWaktu = (iso: string | null | undefined) => {
  if (!iso) return '—'
  const d = new Date(iso)
  if (isNaN(d.getTime())) return iso
  return `${d.getDate()} ${BULAN[d.getMonth()]} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}
export const fmtTanggalPendek = (iso: string) => {
  const p = iso.slice(0, 10).split('-')
  return p.length === 3 ? `${+p[2]}/${+p[1]}` : iso
}
export const KELAS_SENTIMEN: Record<string, string> = {
  positif: 'bg-emerald-100 text-emerald-900 border-emerald-200 dark:bg-emerald-950/70 dark:text-emerald-200 dark:border-emerald-800/60',
  netral: 'bg-stone-200 text-stone-800 border-stone-300 dark:bg-stone-800 dark:text-stone-200 dark:border-stone-700',
  negatif: 'bg-rose-100 text-rose-900 border-rose-200 dark:bg-rose-950/70 dark:text-rose-200 dark:border-rose-800/60',
}
export const SENTIMEN_WARNA: Record<string, string> = {
  positif: '#10b981',
  netral: '#78716c',
  negatif: '#f43f5e',
}
