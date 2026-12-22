import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

const here = (file: string) => path.resolve(import.meta.dirname, file)

// The API runs on Flask (:5000) in development; the built app is served by Flask itself.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': here('src') } },
  server: { host: '127.0.0.1', port: 5173, proxy: { '/api': 'http://127.0.0.1:5000' } },
  // The app, and the page backend/pdf.py prints resumes from.
  build: { rolldownOptions: { input: [here('index.html'), here('print.html')] } },
  test: { environment: 'jsdom', setupFiles: ['./src/test-setup.ts'] },
})
