import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import './index.css'
import './saku.css'

// Terapkan kelas tema secara sinkron sebelum React mount agar bebas FOUC & tetap patuh CSP script-src 'self'
const simpananTema = localStorage.getItem('sigap-tema')
const gelapAwal =
  simpananTema === 'gelap' ||
  (simpananTema === null && window.matchMedia('(prefers-color-scheme: dark)').matches)
document.documentElement.classList.toggle('dark', gelapAwal)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter basename={import.meta.env.BASE_URL.replace(/\/$/, '')}>
      <App />
    </BrowserRouter>
  </StrictMode>,
)
