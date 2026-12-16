// Não é um teste de regressão: tira capturas das telas para conferência visual com o mockup.
import { test } from '@playwright/test'
import { entrar, garantirTermos, tela } from './ajuda'

const DIR = process.env.CAPTURAS_DIR ?? 'e2e/capturas'

test('capturas', async ({ page }) => {
  await page.goto('/login')
  await tela(page).screenshot({ path: `${DIR}/01-login.png` })
  await entrar(page, 'dev-1')
  await page.goto('/termos')
  await tela(page).screenshot({ path: `${DIR}/02-termos.png` })
  await garantirTermos(page)
  await page.goto('/inicio')
  await page.waitForTimeout(600)
  await tela(page).screenshot({ path: `${DIR}/03-inicio.png` })
  for (const [rota, nome] of [['/onboarding', '04-anamnese'], ['/checkin', '05-checkin'], ['/apoio?turno=trn_x', '06-apoio'], ['/relatorio', '09-relatorio-periodo'], ['/ajustes', '10-ajustes']] as const) {
    await page.goto(rota)
    await page.waitForTimeout(700)
    await tela(page).screenshot({ path: `${DIR}/${nome}.png` })
  }
})
