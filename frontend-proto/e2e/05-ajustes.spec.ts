// Fatia "Ajustes": exportar, sair da conta e a confirmação em 2 passos de apagar conta (sem confirmar de verdade).
import { expect, test } from '@playwright/test'
import { entrar, garantirTermos, tela } from './ajuda'

test.beforeEach(async ({ page }) => {
  await entrar(page, 'dev-1')
  await garantirTermos(page)
  await page.goto('/ajustes')
})

test('apagar conta: foco inicial em Cancelar e só libera depois de digitar APAGAR', async ({ page }) => {
  await tela(page).getByRole('button', { name: 'Apagar minha conta' }).click()
  const dialogo = page.getByRole('dialog')
  await expect(dialogo.getByRole('button', { name: 'Cancelar' })).toBeFocused()
  const confirmar = dialogo.getByRole('button', { name: 'Apagar minha conta' })
  await expect(confirmar).toBeDisabled()
  await dialogo.getByLabel(/digite APAGAR/).fill('apagar')
  await expect(confirmar).toBeEnabled()
  await dialogo.getByLabel(/digite APAGAR/).fill('')
  await expect(confirmar).toBeDisabled()
  await dialogo.getByRole('button', { name: 'Cancelar' }).click() // a conta de seed NÃO é apagada
  await expect(dialogo).toHaveCount(0)
})

test('exportar meus dados mostra o resultado ou a indisponibilidade, sem quebrar', async ({ page }) => {
  await tela(page).getByRole('button', { name: /Exportar meus dados/ }).click()
  await expect(tela(page).getByText(/Pedido de cópia|não está habilitada|Não consegui preparar/)).toBeVisible()
})

test('sair da conta volta ao login e limpa o acesso', async ({ page }) => {
  await tela(page).getByRole('button', { name: 'Sair da conta' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Sair da conta' }).click()
  await expect(page).toHaveURL(/\/login/)
  expect(await page.evaluate(() => sessionStorage.getItem('eq.sessao'))).toBeNull()
})
