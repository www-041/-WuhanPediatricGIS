import { defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'
import { analysisService } from './analysis-service.ts'

const apiPort = Number(process.env.WPGIS_API_PORT ?? 8001)
const webPort = Number(process.env.VITE_PORT ?? 5174)
const analysisPort = Number(process.env.WPGIS_ANALYSIS_PORT ?? 8766)

export default defineConfig(({ command, mode }) => ({
  plugins: [vue(), ...(command === 'serve' && mode !== 'test' && process.env.WPGIS_ANALYSIS_MANAGED !== '1' ? [analysisService(analysisPort)] : [])],
  server: {
    host: '127.0.0.1',
    port: webPort,
    strictPort: true,
    proxy: {
      '/spatial-analysis': { target: `http://127.0.0.1:${analysisPort}`, changeOrigin: true, rewrite: path => path.replace(/^\/spatial-analysis/, '') },
      '/api': { target: `http://127.0.0.1:${apiPort}`, changeOrigin: true },
    },
  },
  test: {
    environment: 'happy-dom',
    include: ['src/**/*.test.ts', 'src/**/*.spec.ts'],
    clearMocks: true,
  },
}))
