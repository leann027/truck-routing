import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  base: './', // the app is served under a path prefix (/truck-routing/), so every URL stays relative
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
})
