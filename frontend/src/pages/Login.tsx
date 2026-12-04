import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Moon, Sun } from 'lucide-react'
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
  const [lihat, setLihat] = useState(false)
  const cahayaRef = useRef<HTMLDivElement>(null)

  // cahaya lembut mengikuti kursor (dimatikan bila pengguna memilih kurangi gerak)
  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const el = cahayaRef.current
    if (!el) return
    let raf = 0
    const geser = (e: PointerEvent) => {
      cancelAnimationFrame(raf)
      raf = requestAnimationFrame(() => {
        el.style.left = `${e.clientX}px`
        el.style.top = `${e.clientY}px`
        el.style.opacity = '1'
      })
    }
    const sembunyi = () => { el.style.opacity = '0' }
    window.addEventListener('pointermove', geser, { passive: true })
    window.addEventListener('pointerleave', sembunyi)
    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('pointermove', geser)
      window.removeEventListener('pointerleave', sembunyi)
    }
  }, [])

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
    <div className="relative min-h-screen grid place-items-center p-6 overflow-hidden"
      style={{ background: 'var(--sk-bg)' }}>
      <div className="sk-latar" aria-hidden>
        <div className="sk-petak" />
        <span className="sk-blob b1" />
        <span className="sk-blob b2" />
        <span className="sk-blob b3" />
      </div>
      <div ref={cahayaRef} className="sk-cahaya" aria-hidden />

      <button
        type="button"
        onClick={gantiTema}
        className="btn btn-sm absolute top-4 right-4 z-10"
        title={onTema ? 'Beralih ke mode terang' : 'Beralih ke mode gelap'}
        aria-label="Ganti tema"
      >
        {onTema ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
      </button>

      <form onSubmit={kirim} className="sk-gcard" autoComplete="on">
        <img src="/logo-pasuruan.png" alt="Lambang Kabupaten Pasuruan" className="sk-glogo" />
        <div className="sk-gkicker">Pemerintah Kabupaten Pasuruan</div>
        <h1 className="sk-gjudul">Ruang Kendali <em>Isu Publik</em></h1>
        <p className="sk-ghead">Pantau pemberitaan Pemkab Pasuruan dan seluruh OPD dari banyak kanal berita —
          sentimen, sebaran wilayah, dan sorotan per dinas dalam satu layar.</p>

        <label className="label" htmlFor="u">Nama pengguna</label>
        <input id="u" className="inp" value={u} onChange={(e) => setU(e.target.value)} autoComplete="username"
          autoCapitalize="none" spellCheck={false} placeholder="nama pengguna Anda" required autoFocus />

        <label className="label mt-3" htmlFor="p">Kata sandi</label>
        <span className="relative block">
          <input id="p" type={lihat ? 'text' : 'password'} className="inp pr-16" value={p}
            onChange={(e) => setP(e.target.value)} autoComplete="current-password" placeholder="••••••••" required />
          <button type="button" className="sk-mata" onClick={() => setLihat((v) => !v)}
            aria-label={lihat ? 'Sembunyikan kata sandi' : 'Tampilkan kata sandi'}>
            {lihat ? 'tutup' : 'lihat'}
          </button>
        </span>

        {perluTotp && (
          <>
            <label className="label mt-3" htmlFor="t">Kode autentikator (TOTP)</label>
            <input id="t" className="inp tracking-widest text-center" value={totp}
              onChange={(e) => setTotp(e.target.value)} inputMode="numeric" maxLength={32}
              placeholder="6 digit / kode pemulihan" autoFocus />
          </>
        )}
        {galat && <div className="pesan-galat mt-3" role="alert" aria-live="polite">{galat}</div>}
        <button className="btn btn-pri sk-gbtn w-full justify-center mt-5 py-3" disabled={jalan}>
          {jalan ? 'Memproses…' : 'Masuk ke Ruang Kendali'}
        </button>
        <p className="text-[11px] text-stone-500 text-center mt-4">
          Sesi berakhir otomatis setelah 12 jam · data terlindungi · aktivitas masuk dicatat untuk audit
        </p>
        <div className="sk-gline" aria-hidden>
          <svg viewBox="0 0 400 3" preserveAspectRatio="none">
            <path d="M0 1.5 C90 1.5 120 1.2 200 1.5 C280 1.8 320 1.5 400 1.5" />
          </svg>
        </div>
      </form>
    </div>
  )
}
