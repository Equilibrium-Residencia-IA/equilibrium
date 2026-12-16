// Fatia "Check-in e Apoio": efeitos antes da resposta, Desfazer, idempotência, erro 503, alerta de risco, Apoio e concluir.
import { expect, test, type Page } from '@playwright/test'
import { armar, entrar, enviarMensagem, garantirTermos, tela, tokenDaSessao } from './ajuda'

test.use({ permissions: ['geolocation'], geolocation: { latitude: -23.55, longitude: -46.63 } })
test.describe.configure({ mode: 'serial' })

/** A API limita as buscas de Apoio (GET /v1/limites: 5 por 10 min por conta). Se o limite já foi gasto por execuções
 *  anteriores, o teste se marca como pulado em vez de falhar: a tela "Muitas buscas…" é o comportamento correto. */
async function resultadoOuLimite(page: Page, texto: string | RegExp) {
  const limite = tela(page).getByText('Muitas buscas em pouco tempo')
  const achou = await Promise.race([
    tela(page).getByText(texto).first().waitFor().then(() => 'ok'),
    limite.waitFor().then(() => 'limite'),
  ])
  test.skip(achou === 'limite', 'limite de buscas de Apoio (5 por 10 min) já usado; aguarde e rode de novo')
}

// As buscas de Apoio têm limite por conta (5 por 10 min). Para repetir a suíte sem esperar: E2E_CONTA=dev-2.
const CONTA = (process.env.E2E_CONTA ?? 'dev-1') as 'dev-1' | 'dev-2'

async function abrirCheckin(page: Page) {
  await entrar(page, CONTA)
  await garantirTermos(page)
  await page.goto('/checkin')
  await expect(tela(page).getByRole('log')).toBeVisible()
}

test('Momento salvo aparece ANTES da resposta e o Desfazer funciona', async ({ page }) => {
  await abrirCheckin(page)
  await enviarMensagem(page, 'Hoje passei a tarde lendo no parque com calma.')
  const cartao = tela(page).getByRole('article', { name: 'Momento salvo' }).last()
  await expect(cartao).toBeVisible()
  // ordem no DOM: cartão de gravação antes da fala do assistente que fecha o turno
  const ordem = await tela(page).getByRole('log').evaluate((log) => {
    const filhos = Array.from(log.children).map((c) => (c.tagName === 'ARTICLE' ? 'efeito' : c.classList.contains('linha-chat') ? (c.classList.contains('usuario') ? 'usuario' : 'assistente') : 'outro'))
    return filhos.join(',')
  })
  expect(ordem).toMatch(/usuario,efeito,assistente$/)
  await cartao.getByRole('button', { name: 'Desfazer' }).click()
  await expect(cartao.getByText('Desfeito.')).toBeVisible()
})

test('503: "Tentar de novo" reusa a MESMA chave; se a falha se repetir, "Enviar como nova mensagem" usa chave nova', async ({ page }) => {
  await abrirCheckin(page)
  const chaves: string[] = []
  page.on('request', (r) => { if (r.method() === 'POST' && r.url().includes('/turnos')) chaves.push(r.headers()['idempotency-key']) })
  await armar(page, /Falha técnica pós-gravação/)
  await enviarMensagem(page, 'Fui caminhar na praia e me senti muito leve.')
  await expect(tela(page).getByText(/Não consegui responder agora/)).toBeVisible()
  await tela(page).getByRole('button', { name: 'Tentar de novo' }).click()
  await expect(tela(page).getByRole('button', { name: 'Enviar como nova mensagem' })).toBeVisible() // falha terminal repetida
  expect(chaves.length).toBe(2)
  expect(chaves[0]).toBe(chaves[1]) // mesma chave no retry
  await armar(page, /Falha técnica pós-gravação/, false)
  await tela(page).getByRole('button', { name: 'Enviar como nova mensagem' }).click()
  await expect(tela(page).getByRole('article', { name: 'Momento salvo' }).last()).toBeVisible()
  expect(chaves.length).toBe(3)
  expect(chaves[2]).not.toBe(chaves[0]) // chave nova só por ação explícita
  await expect(tela(page).getByText(/Continuo sem conseguir/)).toHaveCount(0)
})

test('alerta de risco: sem cartão de gravação, campo utilizável e Apoio com unidades', async ({ page }) => {
  await abrirCheckin(page)
  await armar(page, /Triagem em alerta/)
  const antes = await tela(page).getByRole('article').count()
  await enviarMensagem(page, 'Hoje está tudo pesado demais para mim.')
  const cta = tela(page).getByRole('link', { name: 'Quero ajuda agora' })
  await expect(cta).toBeVisible()
  expect(await tela(page).getByRole('article').count()).toBe(antes) // nenhum cartão novo
  await expect(tela(page).getByLabel('Escreva sua mensagem')).toBeEnabled()
  await armar(page, /Triagem em alerta/, false)
  await cta.click()
  await expect(page).toHaveURL(/\/apoio\?turno=trn_/)
  await expect(tela(page).getByRole('link', { name: /Ligar para o CVV/ })).toHaveAttribute('href', 'tel:188')
  await expect(tela(page).getByRole('link', { name: /Ligar para o SAMU/ })).toHaveAttribute('href', 'tel:192')
  await tela(page).getByRole('button', { name: 'Permitir localização' }).click()
  await resultadoOuLimite(page, 'Unidades de apoio perto de você')
  await expect(tela(page).getByText('Unidades de apoio perto de você')).toBeVisible()
  await expect(tela(page).getByText(/Confirme o horário de atendimento/)).toBeVisible()
  expect(await page.evaluate(() => JSON.stringify(localStorage) + JSON.stringify(sessionStorage) + location.href)).not.toMatch(/-23\.55|-46\.63/) // coordenadas não ficam em lugar nenhum
})

test('Apoio: parcial, sem resultados e indisponível mantêm os botões de ligar', async ({ page }) => {
  await abrirCheckin(page)
  await armar(page, /Triagem em alerta/)
  await enviarMensagem(page, 'Não estou aguentando mais isso tudo.')
  const url = await tela(page).getByRole('link', { name: 'Quero ajuda agora' }).getAttribute('href')
  await armar(page, /Triagem em alerta/, false)
  const casos: [RegExp, RegExp][] = [
    [/Places parcial/, /Não consegui buscar .* agora/],
    [/Places sem resultados/, /Nenhuma unidade em 5 km/],
    [/Places indisponível/, /A busca não está disponível agora/],
  ]
  for (const [simulador, texto] of casos) {
    await page.goto(url!)
    await armar(page, simulador)
    await tela(page).getByRole('button', { name: 'Permitir localização' }).click()
    await resultadoOuLimite(page, texto)
    await expect(tela(page).getByText(texto).first()).toBeVisible()
    await expect(tela(page).getByRole('link', { name: /Ligar para o CVV/ })).toBeVisible()
    await armar(page, simulador, false)
  }
})

test('concluir apaga a conversa; "Agora não" não apaga nada', async ({ page }) => {
  await abrirCheckin(page)
  await page.goto('/checkin/fechamento')
  await tela(page).getByRole('button', { name: 'Agora não' }).click()
  await expect(page).toHaveURL(/\/checkin$/)
  await expect(tela(page).getByRole('log').locator('.linha-chat').first()).toBeVisible() // continua lá

  await page.goto('/checkin/fechamento')
  await tela(page).getByRole('button', { name: 'Concluir check-in' }).click()
  const continuar = page.getByRole('button', { name: 'Continuar conversando' })
  await expect(continuar).toBeFocused() // ação segura é o foco inicial
  await page.getByRole('button', { name: 'Concluir e apagar a conversa' }).click()
  await expect(page).toHaveURL(/\/inicio/)
  // A prova está na API: depois de concluir, não há conversa ativa.
  const r = await page.request.get('/v1/chat/ativo', { headers: { Authorization: `Bearer ${await tokenDaSessao(page)}` } })
  expect(r.status()).toBe(200)
  expect((await r.json()).conversa).toBeNull()
})
