import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

// Proxy do dev server: /v1 e /dev vão para a API local (mesma origem, sem depender de CORS).
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const alvo = env.VITE_API_PROXY || 'http://localhost:8000'
  const proxy = Object.fromEntries(
    ['/v1', '/dev', '/health', '/ready', '/openapi.json'].map((rota) => [rota, { target: alvo, changeOrigin: true }]),
  )
  return {
    plugins: [vue()],
    resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
    server: { port: 5173, strictPort: true, proxy },
    test: { environment: 'jsdom', include: ['tests/**/*.test.ts'] },
  }
})
