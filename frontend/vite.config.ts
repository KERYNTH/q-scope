import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

const backendProxyTarget = process.env.QSCOPE_BACKEND_PROXY_TARGET ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    // The browser only talks to the frontend origin; /api is forwarded to the backend.
    proxy: { '/api': { target: backendProxyTarget, changeOrigin: true } },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/tests/setupTests.ts'],
  },
})
