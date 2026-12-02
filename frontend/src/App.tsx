import { createContext, useContext, useEffect, useState } from 'react'
import { Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { api, GalatAPI } from './api/client'
import type { Saya } from './api/types'
import Shell from './components/Shell'
import Berita from './pages/Berita'
import Isu from './pages/Isu'
import KataKunciAkun from './pages/KataKunciAkun'
import KinerjaOpd from './pages/KinerjaOpd'
import Laporan from './pages/Laporan'
import Login from './pages/Login'
import Metodologi from './pages/Metodologi'
import PantauanSosmed from './pages/PantauanSosmed'
import Pemetaan from './pages/Pemetaan'
import Pengaturan from './pages/Pengaturan'
import Peringatan from './pages/Peringatan'
import RatingSosmed from './pages/RatingSosmed'
import RuangKendali from './pages/RuangKendali'
import Sumber from './pages/Sumber'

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

export default function App() {
  const [saya, setSaya] = useState<Saya | null>(null)
  const [muat, setMuat] = useState(true)
  const [gelap, setGelap] = useState(() => localStorage.getItem('sigap-tema') === 'gelap')

  useEffect(() => {
    document.documentElement.classList.toggle('dark', gelap)
    localStorage.setItem('sigap-tema', gelap ? 'gelap' : 'terang')
  }, [gelap])

  useEffect(() => {
    api.get<Saya>('/api/v1/auth/saya')
      .then(setSaya)
      .catch(() => setSaya(null))
      .finally(() => setMuat(false))
  }, [])

  const sesi: SesiCtx = {
    saya, muat,
    peran: saya?.peran ?? null,
    bolehUbah: (sumber) => !!saya && (HAK_UBAH[sumber] ?? ['admin']).includes(saya.peran),
    masuk: async (u, p, kodeTotp) => {
      const j = await api.post<Saya>('/api/v1/auth/masuk', { username: u, password: p, kode_totp: kodeTotp })
      setSaya(j)
    },
    keluar: async () => {
      try { await api.post('/api/v1/auth/keluar') } catch { /* sesi mungkin sudah habis */ }
      setSaya(null)
    },
  }

  return (
    <CtxSesi.Provider value={sesi}>
      <Routes>
        <Route path="/masuk" element={<Login onTema={gelap} gantiTema={() => setGelap(!gelap)} />} />
        <Route element={<Pelindung />}>
          <Route element={<Shell gelap={gelap} setGelap={() => setGelap(!gelap)} />}>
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
    </CtxSesi.Provider>
  )
}

export { GalatAPI }
