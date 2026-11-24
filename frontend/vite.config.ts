import { defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'

const apiPort = Number(process.env.WPGIS_API_PORT ?? 8001)
const webPort = Number(process.env.VITE_PORT ?? 5174)

export default defineConfig({
  plugins: [vue()],
  server: {
    host: '127.0.0.1',
    port: webPort,
    strictPort: true,
    proxy: {
      '/api': { target: `http://127.0.0.1:${apiPort}`, changeOrigin: true },
    },
  },
  test: {
    environment: 'happy-dom',
    include: ['src/**/*.test.ts', 'src/**/*.spec.ts'],
    clearMocks: true,
  },
})
