import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The UI talks to the existing FastAPI backend at http://127.0.0.1:8731 through a same-origin /api proxy,
// so the backend needs no CORS configuration and stays loopback-only.
const backend = process.env.EBR_API_URL || 'http://127.0.0.1:8731'
const proxy = { '/api': { target: backend, changeOrigin: true, rewrite: (path) => path.replace(/^\/api/, '') } }

export default defineConfig({
  plugins: [react()],
  server: { host: '127.0.0.1', port: Number(process.env.EBR_UI_PORT || 5173), strictPort: true, proxy },
  preview: { host: '127.0.0.1', port: Number(process.env.EBR_UI_PORT || 5173), strictPort: true, proxy },
})
