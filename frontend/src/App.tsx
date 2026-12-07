import { createContext, lazy, Suspense, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { api, bersihkanCacheApi, daftarkanSesiHabis, GalatAPI } from './api/client'
import type { Saya } from './api/types'
import ErrorBoundary from './components/ErrorBoundary'
import Shell from './components/Shell'
import Login from './pages/Login'

// Route-level code splitting agar ukuran bundle awal tetap ringan & halaman dimuat sesuai kebutuhan
const RuangKendali = lazy(() => import('./pages/RuangKendali'))
const Berita = lazy(() => import('./pages/Berita'))
const Isu = lazy(() => import('./pages/Isu'))
const Peringatan = lazy(() => import('./pages/Peringatan'))
const PantauanSosmed = lazy(() => import('./pages/PantauanSosmed'))
const Pemetaan = lazy(() => import('./pages/Pemetaan'))
const KinerjaOpd = lazy(() => import('./pages/KinerjaOpd'))
const RatingSosmed = lazy(() => import('./pages/RatingSosmed'))
const Laporan = lazy(() => import('./pages/Laporan'))
const Sumber = lazy(() => import('./pages/Sumber'))
const KataKunciAkun = lazy(() => import('./pages/KataKunciAkun'))
const Metodologi = lazy(() => import('./pages/Metodologi'))
const Pengaturan = lazy(() => import('./pages/Pengaturan'))
const ConsoleApp = lazy(() => import('./console/ConsoleApp'))

function apakahHostKonsol(): boolean {
  const host = window.location.hostname.toLowerCase()
  return host.startsWith('agent.') || host.startsWith('console.') || window.location.pathname.startsWith('/konsol')
}

interface SesiCtx {
  saya: Saya | null
  muat: boolean
  masuk: (u: string, p: string, kodeTotp?: string) => Promise<void>
  keluar: () => Promise<void>
  peran: string | null
  bolehUbah: (sumber: string) => boolean
}

const HAK_UBAH: Record<string, string[]> = {
  'kata-kunci': ['admin'], akun: ['admin'], opd: ['admin'], notifikasi: ['admin'], pengguna: ['admin'],
  isu: ['admin', 'analis'], koreksi: ['admin', 'analis'], kategori: ['admin'], sumber: ['admin'],
  pengaturan: ['admin'], job: ['admin'], peringatan: ['admin', 'analis', 'operator', 'pimpinan', 'opd'],
}

const CtxSesi = createContext<SesiCtx>(null!)
export const useSesi = () => useContext(CtxSesi)

function Pelindung() {
  const { saya, muat } = useSesi()
  const lok = useLocation()
  if (muat) return <div className="muat">Memeriksa sesi…</div>
  if (!saya) return <Navigate to="/masuk" state={{ dari: lok.pathname }} replace />
  return <Outlet />
}

function MemuatHalaman() {
  return <div className="muat">Memuat halaman…</div>
}

export default function App() {
  const [saya, setSaya] = useState<Saya | null>(null)
  const [muat, setMuat] = useState(true)
  const [gelap, setGelap] = useState(() => {
    const tersimpan = localStorage.getItem('sigap-tema')
    if (tersimpan === 'gelap') return true
    if (tersimpan === 'terang') return false
    return window.matchMedia('(prefers-color-scheme: dark)').matches
  })

  useEffect(() => {
    document.documentElement.classList.toggle('dark', gelap)
    localStorage.setItem('sigap-tema', gelap ? 'gelap' : 'terang')
  }, [gelap])

  useEffect(() => {
    daftarkanSesiHabis(() => setSaya(null))
    return () => daftarkanSesiHabis(null)
  }, [])

  useEffect(() => {
    const ac = new AbortController()
    api
      .get<Saya>('/api/v1/auth/saya', { signal: ac.signal })
      .then(setSaya)
      .catch((err) => {
        if ((err as Error).name !== 'AbortError') setSaya(null)
      })
      .finally(() => {
        if (!ac.signal.aborted) setMuat(false)
      })
    return () => ac.abort()
  }, [])

  const toggleTema = useCallback(() => setGelap((v) => !v), [])

  const sesi = useMemo<SesiCtx>(
    () => ({
      saya,
      muat,
      peran: saya?.peran ?? null,
      bolehUbah: (sumber) => !!saya && (HAK_UBAH[sumber] ?? ['admin']).includes(saya.peran),
      masuk: async (u, p, kodeTotp) => {
        bersihkanCacheApi()
        const j = await api.post<Saya>('/api/v1/auth/masuk', { username: u, password: p, kode_totp: kodeTotp })
        setSaya(j)
      },
      keluar: async () => {
        try {
          await api.post('/api/v1/auth/keluar')
        } catch { /* sesi mungkin sudah habis */ }
        bersihkanCacheApi()
        setSaya(null)
      },
    }),
    [saya, muat],
  )

  const modeKonsol = apakahHostKonsol()

  return (
    <ErrorBoundary>
      <CtxSesi.Provider value={sesi}>
        <Suspense fallback={<MemuatHalaman />}>
          {modeKonsol ? (
            <ConsoleApp gelap={gelap} setGelap={toggleTema} />
          ) : (
            <Routes>
              <Route path="/masuk" element={<Login onTema={gelap} gantiTema={toggleTema} />} />
              <Route element={<Pelindung />}>
                <Route element={<Shell gelap={gelap} setGelap={toggleTema} />}>
                  <Route path="/" element={<RuangKendali />} />
                  <Route path="/berita" element={<Berita />} />
                  <Route path="/isu" element={<Isu />} />
                  <Route path="/peringatan" element={<Peringatan />} />
                  <Route path="/sosmed" element={<PantauanSosmed />} />
                  <Route path="/peta" element={<Pemetaan />} />
                  <Route path="/opd" element={<KinerjaOpd />} />
                  <Route path="/rating-sosmed" element={<RatingSosmed />} />
                  <Route path="/laporan" element={<Laporan />} />
                  <Route path="/sumber" element={<Sumber />} />
                  <Route path="/kelola" element={<KataKunciAkun />} />
                  <Route path="/metodologi" element={<Metodologi />} />
                  <Route path="/pengaturan" element={<Pengaturan />} />
                </Route>
              </Route>
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          )}
        </Suspense>
      </CtxSesi.Provider>
    </ErrorBoundary>
  )
}

export { GalatAPI }
