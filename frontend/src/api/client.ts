/** Klien API SIGAP — sesi kuki HttpOnly; setiap permintaan tulis menyertakan header CSRF. */

/** Akar aplikasi (mis. "/baru") — mengikuti `base` Vite agar bisa dipasang di sub-path. */
const AKAR = (import.meta.env.BASE_URL || '/').replace(/\/$/, '')

export class GalatAPI extends Error {
  status: number
  constructor(status: number, pesan: string) {
    super(pesan)
    this.status = status
  }
}

async function minta<T>(jalan: string, opsi: RequestInit = {}): Promise<T> {
  const tulis = opsi.method && opsi.method !== 'GET'
  const headers = new Headers(opsi.headers)
  if (opsi.body) headers.set('Content-Type', 'application/json')
  if (tulis) headers.set('X-Sigap-CSRF', '1')
  const r = await fetch(AKAR + jalan, { ...opsi, headers, credentials: 'same-origin' })
  if (!r.ok) {
    let pesan = `HTTP ${r.status}`
    try {
      const j = await r.json()
      if (j && typeof j.galat === 'string') pesan = j.galat
    } catch { /* balasan bukan JSON — pakai status */ }
    throw new GalatAPI(r.status, pesan)
  }
  if (r.status === 204) return undefined as T
  const jenis = r.headers.get('content-type') || ''
  if (jenis.includes('application/json')) return r.json() as Promise<T>
  return r as unknown as T
}

export const api = {
  get: <T>(jalan: string) => minta<T>(jalan),
  post: <T>(jalan: string, badan?: unknown) =>
    minta<T>(jalan, { method: 'POST', body: badan === undefined ? undefined : JSON.stringify(badan) }),
  delete: <T>(jalan: string) => minta<T>(jalan, { method: 'DELETE' }),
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
  positif: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300',
  netral: 'bg-stone-200 text-stone-700 dark:bg-stone-700/60 dark:text-stone-200',
  negatif: 'bg-rose-100 text-rose-800 dark:bg-rose-900/40 dark:text-rose-300',
}
export const SENTIMEN_WARNA: Record<string, string> = { positif: '#059669', netral: '#78716c', negatif: '#e11d48' }
