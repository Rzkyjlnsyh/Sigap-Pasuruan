import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Proxy dev ke backend FastAPI lokal (uvicorn di 8001)
export default defineConfig({
  base: process.env.VITE_BASE || '/',
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8001', changeOrigin: true },
    },
  },
  build: { sourcemap: false, chunkSizeWarningLimit: 900 },
})
