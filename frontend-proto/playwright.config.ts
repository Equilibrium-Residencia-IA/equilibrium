import { defineConfig } from '@playwright/test'

// Smoke E2E contra a API LOCAL real (modo local, provedores falsos). Suba a API antes (docs/API_LOCAL.md).
export default defineConfig({
  testDir: 'e2e',
  timeout: 60_000,
  workers: 1, // as duas contas de seed são compartilhadas
  use: { baseURL: 'http://localhost:5173', viewport: { width: 1280, height: 900 }, locale: 'pt-BR', timezoneId: 'America/Sao_Paulo' },
  webServer: { command: 'npm run dev', url: 'http://localhost:5173', reuseExistingServer: true, timeout: 60_000 },
})
