// Fatia "Perfil": Anamnese sem criar Momentos (as telas de Momentos e Memórias foram removidas do app).
import { expect, test } from '@playwright/test'
import { entrar, garantirTermos, tela, tokenDaSessao } from './ajuda'

test.describe.configure({ mode: 'serial' })

test.beforeEach(async ({ page }) => {
  await entrar(page, 'dev-1')
  await garantirTermos(page)
})

test('Anamnese: renderiza o esquema da API e pular não cria nem Momento nem texto "prefiro não responder"', async ({ page }) => {
  const token = await tokenDaSessao(page)
  const antes = await (await page.request.get('/v1/momentos?limite=100', { headers: { Authorization: `Bearer ${token}` } })).json()
  await page.goto('/onboarding')
  await expect(tela(page).getByText(/Pergunta 1 de \d+/)).toBeVisible()
  await tela(page).getByRole('button', { name: 'Prefiro não responder' }).click()
  const depois = await (await page.request.get('/v1/momentos?limite=100', { headers: { Authorization: `Bearer ${token}` } })).json()
  expect(depois.itens.length).toBe(antes.itens.length) // onboarding nunca cria Momentos
  const mem = await (await page.request.get('/v1/perfil/memorias?limite=100', { headers: { Authorization: `Bearer ${token}` } })).json()
  expect(JSON.stringify(mem)).not.toMatch(/prefiro n(ã|\\u00e3)o responder/i)
})
