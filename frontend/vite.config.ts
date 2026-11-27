import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
export default defineConfig({
  plugins: [react()],
  optimizeDeps: { exclude: ['@ffmpeg/ffmpeg', '@ffmpeg/util'] },
  server: { headers: { 'Cross-Origin-Opener-Policy': 'same-origin', 'Cross-Origin-Embedder-Policy': 'require-corp' },
    proxy: { '/api': process.env.API_ORIGIN || 'http://127.0.0.1:18004', '/health': process.env.API_ORIGIN || 'http://127.0.0.1:18004' } },
  test: { environment: 'jsdom', include: ['src/**/*.test.{ts,tsx}'], globals: true },
})
