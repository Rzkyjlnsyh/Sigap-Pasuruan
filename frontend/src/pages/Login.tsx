import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { GalatAPI } from '../api/client'
import { useSesi } from '../App'

export default function Login({ onTema, gantiTema }: { onTema: boolean; gantiTema: () => void }) {
  const { masuk } = useSesi()
  const nav = useNavigate()
  const lok = useLocation() as { state?: { dari?: string } }
  const [u, setU] = useState('')
  const [p, setP] = useState('')
  const [totp, setTotp] = useState('')
  const [perluTotp, setPerluTotp] = useState(false)
  const [galat, setGalat] = useState('')
  const [jalan, setJalan] = useState(false)

  async function kirim(e: React.FormEvent) {
    e.preventDefault()
    setGalat('')
    setJalan(true)
    try {
      await masuk(u.trim(), p, totp.trim() || undefined)
      nav(lok.state?.dari || '/', { replace: true })
    } catch (err) {
      const pesan = err instanceof GalatAPI ? err.message : 'Gagal masuk — coba lagi.'
      if (pesan.includes('TOTP')) setPerluTotp(true)
      setGalat(pesan)
    } finally {
      setJalan(false)
    }
  }

  return (
    <div className="min-h-screen grid place-items-center bg-gradient-to-b from-sigap-50 to-stone-100 dark:from-stone-900 dark:to-stone-950 p-6">
      <button onClick={gantiTema} className="btn btn-sm absolute top-4 right-4" title="Ganti tema">{onTema ? '☀️' : '🌙'}</button>
      <form onSubmit={kirim} className="w-full max-w-sm kartu shadow-xl rounded-3xl p-7" autoComplete="on">
        <div className="text-center mb-5">
          <img src="/logo-pasuruan.png" alt="Logo Pemkab Pasuruan" className="w-16 h-16 mx-auto rounded-2xl bg-white border border-stone-200 p-1.5" />
          <h1 className="text-xl font-bold mt-3">SIGAP Pasuruan</h1>
          <p className="text-xs text-stone-500 mt-1">Ruang Kendali Isu Publik — Pemerintah Kabupaten Pasuruan</p>
        </div>
        <label className="label" htmlFor="u">Nama pengguna</label>
        <input id="u" className="inp" value={u} onChange={(e) => setU(e.target.value)} autoComplete="username"
          autoCapitalize="none" required autoFocus />
        <label className="label mt-3" htmlFor="p">Kata sandi</label>
        <input id="p" type="password" className="inp" value={p} onChange={(e) => setP(e.target.value)}
          autoComplete="current-password" required />
        {perluTotp && (
          <>
            <label className="label mt-3" htmlFor="t">Kode autentikator (TOTP)</label>
            <input id="t" className="inp tracking-widest text-center" value={totp}
              onChange={(e) => setTotp(e.target.value)} inputMode="numeric" maxLength={32}
              placeholder="6 digit / kode pemulihan" autoFocus />
          </>
        )}
        {galat && <div className="pesan-galat mt-3" role="alert">{galat}</div>}
        <button className="btn btn-pri w-full justify-center mt-5 py-2.5" disabled={jalan}>
          {jalan ? 'Memproses…' : 'Masuk'}
        </button>
        <p className="text-[11px] text-stone-400 text-center mt-4">
          Sesi berakhir otomatis · data terlindungi · aktivitas masuk dicatat untuk audit
        </p>
      </form>
    </div>
  )
}
