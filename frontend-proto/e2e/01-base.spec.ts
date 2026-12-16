// Fatia "Base": login com conta de seed, GET /v1/me, isolamento entre contas (REQ-05) e sessão expirada (401).
import { expect, test } from '@playwright/test'
import { entrar, enviarMensagem, garantirTermos, painel, tela } from './ajuda'

test('login com conta de seed chama GET /v1/me e abre o início', async ({ page }) => {
  const me = page.waitForResponse((r) => r.url().includes('/v1/me') && r.status() === 200)
  await entrar(page, 'dev-1')
  await page.goto('/inicio')
  await me
  await expect(tela(page).getByRole('link', { name: /Preciso de ajuda agora/ })).toBeVisible()
})

test('duas contas não veem o chat uma da outra', async ({ page }) => {
  await entrar(page, 'dev-1')
  await garantirTermos(page)
  await page.goto('/checkin')
  const unico = `Texto exclusivo ${Date.now()} da conta um para ver o isolamento.`
  await enviarMensagem(page, unico)
  await expect(tela(page).getByText(unico)).toBeVisible()
  await expect(tela(page).getByRole('article', { name: /Momento salvo/ })).toBeVisible()
  const dr = await painel(page)
  const novoToken = page.waitForResponse((r) => r.url().includes('/dev/token'))
  await dr.getByRole('button', { name: 'dev-2', exact: true }).click()
  await novoToken
  await expect(dr.getByRole('button', { name: 'dev-2', exact: true })).toHaveClass(/on/)
  await garantirTermos(page) // a segunda conta ainda não aceitou os termos neste navegador
  await page.goto('/checkin')
  await expect(tela(page).getByRole('log')).toBeVisible()
  await expect(tela(page).getByText(unico)).toHaveCount(0)
})

test('sessão expirada leva ao login e explica', async ({ page }) => {
  await entrar(page, 'dev-1')
  await garantirTermos(page)
  await page.goto('/inicio')
  const dr = await painel(page)
  await dr.getByLabel(/Renovar token de DEV/).uncheck()
  await dr.getByRole('button', { name: /Expirar sessão agora/ }).click()
  // Navegação interna (sem recarregar): recarregar zeraria o "renovar sozinho" do painel.
  await tela(page).getByRole('button', { name: /Começar agora|Fazer meu check-in|Continuar check-in/ }).click()
  await expect(page).toHaveURL(/\/login/)
  await expect(tela(page).getByText(/Sua sessão terminou/)).toBeVisible()
})
