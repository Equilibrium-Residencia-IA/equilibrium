import { expect, type Page } from '@playwright/test'

export async function entrar(page: Page, conta: 'dev-1' | 'dev-2') {
  await page.goto('/login')
  await page.getByRole('button', { name: conta, exact: true }).click()
  await expect(page).toHaveURL(/\/(inicio|termos)/)
}

/** Aceita os termos (dois consentimentos separados). Só na primeira vez da conta: o aceite fica na API (`/v1/me/consentimentos`). */
export async function garantirTermos(page: Page) {
  await page.goto('/termos')
  const botao = page.getByRole('button', { name: 'Aceitar e continuar' })
  const aparece = await botao.waitFor({ state: 'visible', timeout: 4000 }).then(() => true, () => false)
  if (aparece) {
    await page.getByLabel(/Li e aceito/).check()
    await page.getByLabel(/Autorizo o uso/).check()
    await botao.click()
    await expect(page).not.toHaveURL(/\/termos/)
  }
}

export async function aceitarTermos(page: Page) {
  if (!page.url().includes('/termos')) return
  await page.getByLabel(/Li e aceito/).check()
  await page.getByLabel(/Autorizo o uso/).check()
  await page.getByRole('button', { name: 'Aceitar e continuar' }).click()
  await expect(page).not.toHaveURL(/\/termos/)
}

export const tela = (page: Page) => page.locator('.frame')

/** Abre o painel de desenvolvedor (fechado por padrão) e o devolve. */
export async function painel(page: Page) {
  const dr = page.getByRole('complementary', { name: 'Painel de desenvolvedor' })
  if (!(await dr.isVisible())) await page.getByRole('button', { name: 'Abrir painel de desenvolvedor' }).click()
  return dr
}

/** Liga/desliga um simulador de falha (X-Debug-Simulate) pelo rótulo do painel. */
export async function armar(page: Page, rotulo: string | RegExp, ligado = true) {
  const dr = await painel(page)
  await dr.getByLabel(rotulo).setChecked(ligado)
}

/** Token da sessão atual (só para chamadas diretas de teste à API; nunca é impresso). */
export const tokenDaSessao = (page: Page) =>
  page.evaluate(() => (JSON.parse(sessionStorage.getItem('eq.sessao') ?? '{}') as { token?: string }).token ?? '')

/** Envia uma mensagem no check-in e espera o fim do turno. */
export async function enviarMensagem(page: Page, texto: string) {
  await page.getByLabel('Escreva sua mensagem').fill(texto)
  await page.getByRole('button', { name: 'Enviar mensagem' }).click()
}
