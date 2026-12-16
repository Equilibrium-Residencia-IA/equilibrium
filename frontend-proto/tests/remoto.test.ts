import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

beforeEach(() => { sessionStorage.clear(); localStorage.clear(); vi.resetModules() })
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs() })

const formRemoto = {
  versao_formulario: 'checkin-v1',
  campos: [
    { campo_id: 'ocupacao', chave_semantica: 'ocupacao', tipo: 'opcao', regras: { rotulo: 'Qual é sua principal ocupação hoje?', opcoes: ['Trabalho', 'Faculdade / Estudos'] } },
    { campo_id: 'lazer_bem_estar', chave_semantica: 'lazer_bem_estar', tipo: 'texto', regras: { rotulo: 'O que você gosta de fazer?', max_caracteres: 200 } },
  ],
  respostas: { ocupacao: { memoria_id: 'm1', valor: 'Trabalho', texto: 'x', revisao: 2, estado: 'ativo' } },
}

describe('formulário do backend remoto', () => {
  it('vira o esquema que a tela de Anamnese renderiza (pergunta, opções, ordem)', async () => {
    const { onboardingDoRemoto } = await import('@/api/remoto')
    const o = onboardingDoRemoto(formRemoto)
    expect(o.versao_formulario).toBe('checkin-v1')
    expect(o.campos?.map((c) => [c.campo_id, c.tipo, c.ordem, c.pergunta])).toEqual([
      ['ocupacao', 'opcao', 1, 'Qual é sua principal ocupação hoje?'],
      ['lazer_bem_estar', 'texto', 2, 'O que você gosta de fazer?'],
    ])
    expect(o.campos?.[0].regras).toEqual({ opcoes: ['Trabalho', 'Faculdade / Estudos'], rotulos: { Trabalho: 'Trabalho', 'Faculdade / Estudos': 'Faculdade / Estudos' } })
    expect((o.respostas as Record<string, { revisao: number }>).ocupacao.revisao).toBe(2)
  })

  it('envia só valor e revisão esperada por campo', async () => {
    const { respostasParaORemoto } = await import('@/api/remoto')
    expect(respostasParaORemoto({ ocupacao: { valor: 'Trabalho', texto_livre: 'x', revisao_esperada: 2 }, lazer_bem_estar: { valor: 'ler', revisao_esperada: null } } as never))
      .toEqual({ ocupacao: { valor: 'Trabalho', revisao_esperada: 2 }, lazer_bem_estar: { valor: 'ler', revisao_esperada: null } })
  })

  it('termos: sem rota no remoto, o aceite fica neste navegador, por conta', async () => {
    const { consentimentoLocal, aceitarLocal } = await import('@/api/remoto')
    expect(consentimentoLocal('a@b.co').completo).toBe(false)
    expect(aceitarLocal('a@b.co').completo).toBe(true)
    expect(consentimentoLocal('a@b.co').completo).toBe(true)
    expect(consentimentoLocal('outra@b.co').completo).toBe(false)
  })
})

describe('login no backend remoto', () => {
  it('usa /v1/auth/login e lê access_token/refresh_token; renova e sai com refresh_token', async () => {
    vi.stubEnv('VITE_BACKEND', 'remoto')
    const chamadas: { url: string; corpo: Record<string, unknown> }[] = []
    const respostas: Record<string, unknown> = {
      '/v1/auth/login': { access_token: 't1', refresh_token: 'r1', usuario_id: 'u', diario_id: 'd' },
      '/v1/auth/renovar': { access_token: 't2', refresh_token: 'r2' },
    }
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      chamadas.push({ url, corpo: JSON.parse(String(init?.body ?? '{}')) })
      const r = respostas[url]
      return r ? new Response(JSON.stringify(r), { status: 200 }) : new Response(null, { status: 204 })
    }))
    const auth = await import('@/api/auth')
    await auth.entrarComCredenciais(' A@B.co ', 'senha-boa-123')
    expect(chamadas[0]).toEqual({ url: '/v1/auth/login', corpo: { email: 'a@b.co', senha: 'senha-boa-123' } })
    expect(auth.token()).toBe('t1')
    expect(await auth.renovar()).toBe(true)
    expect(chamadas[1].corpo).toEqual({ refresh_token: 'r1' })
    expect(auth.token()).toBe('t2')
    auth.sair()
    await vi.waitFor(() => expect(chamadas.at(-1)?.url).toBe('/v1/auth/sair'))
    expect(chamadas.at(-1)?.corpo).toEqual({ refresh_token: 'r2' })
  })
})
