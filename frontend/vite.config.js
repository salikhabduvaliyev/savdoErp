import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/admin': 'http://127.0.0.1:8000',
      '/static': 'http://127.0.0.1:8000',
      '/download': 'http://127.0.0.1:8000', // mobil ilova APK
      '^/app/?$': 'http://127.0.0.1:8000', // qisqa havola — eng oxirgi APK
    },
  },
})
