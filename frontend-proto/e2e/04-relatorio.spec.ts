// Fatia "Relatório": pedido, polling até o resultado e idempotência (mesmo pedido = mesmo id).
import { expect, test } from '@playwright/test'
import { entrar, garantirTermos, tela } from './ajuda'

test('gerar relatório mostra o resultado e repetir o mesmo pedido devolve o MESMO id', async ({ page }) => {
  await entrar(page, 'dev-1')
  await garantirTermos(page)
  await page.goto('/relatorio')
  await tela(page).getByRole('button', { name: 'Últimos 7 dias' }).click()
  await tela(page).getByRole('button', { name: 'Gerar relatório' }).click()
  await expect(page).toHaveURL(/\/relatorio\/rel_/)
  const id = page.url().split('/').pop()
  await expect(tela(page).getByRole('heading', { name: 'Resumo escrito' })).toBeVisible({ timeout: 40_000 })
  await expect(tela(page).getByText(/Momentos?$/).first()).toBeVisible()
  await expect(tela(page).getByText(/inferências, não uma medida/)).toBeVisible() // emoções são inferência automática

  await page.goto('/relatorio')
  await tela(page).getByRole('button', { name: 'Últimos 7 dias' }).click()
  await tela(page).getByRole('button', { name: 'Gerar relatório' }).click()
  await expect(page).toHaveURL(/\/relatorio\/rel_/)
  expect(page.url().split('/').pop()).toBe(id) // idempotência: mesma chave, mesmo relatório
})

test('período invertido é barrado no cliente', async ({ page }) => {
  await entrar(page, 'dev-1')
  await garantirTermos(page)
  await page.goto('/relatorio')
  await tela(page).getByLabel('De').fill('2026-12-10')
  await tela(page).getByLabel('Até').fill('2026-12-01')
  await expect(tela(page).getByRole('alert').filter({ hasText: /não pode ser anterior/ })).toBeVisible()
  await expect(tela(page).getByRole('button', { name: 'Gerar relatório' })).toBeDisabled()
})
