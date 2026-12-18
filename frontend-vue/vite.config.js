import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const backendTarget = `http://127.0.0.1:${process.env.QC_PORT || 8863}`

export default defineConfig({
  plugins: [vue()],
  build: {
    outDir: '../frontend-dist',
    emptyOutDir: true,
  },
  server: {
    host: '0.0.0.0',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': backendTarget,
    },
  },
})
