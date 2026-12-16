import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

beforeEach(() => { sessionStorage.clear() })
afterEach(() => { vi.unstubAllGlobals() })

type Resp = { status: number; corpo?: unknown }

/** fetch falso: cada rota devolve a resposta combinada; registra as chamadas (rota + corpo). */
function simularApi(rotas: Record<string, Resp | Resp[]>) {
  const chamadas: { url: string; corpo: Record<string, unknown> }[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    chamadas.push({ url, corpo: JSON.parse(String(init?.body ?? '{}')) })
    const r = rotas[url]
    const resp = Array.isArray(r) ? r.shift() : r
    if (!resp) return new Response('', { status: 404 })
    return new Response(resp.corpo === undefined ? null : JSON.stringify(resp.corpo), { status: resp.status, headers: { 'content-type': 'application/json' } })
  }))
  return chamadas
}

const sessaoApi = (t = 'tk', r = 'rf') => ({ status: 200, corpo: { token: t, token_renovacao: r, expira_em_segundos: 900 } })

describe('login real', () => {
  it('entra com e-mail e senha pela API e guarda acesso e renovação (nunca a senha)', async () => {
    const chamadas = simularApi({ '/v1/auth/entrar': sessaoApi() })
    const auth = await import('@/api/auth')
    await auth.entrarComCredenciais('  Voce@Local.DEV ', 'segredo-123')
    expect(chamadas[0].url).toBe('/v1/auth/entrar')
    expect(chamadas[0].corpo).toEqual({ email: 'voce@local.dev', senha: 'segredo-123' })
    expect(auth.token()).toBe('tk')
    expect(auth.contaAtual()).toBe('voce@local.dev')
    expect(sessionStorage.getItem('eq.sessao')).not.toContain('segredo-123')
  })

  it('401 vira senha-incorreta e 429 vira bloqueada, sem abrir sessão', async () => {
    simularApi({ '/v1/auth/entrar': [{ status: 401, corpo: { codigo: 'nao_autorizado' } }, { status: 429, corpo: { codigo: 'limite' } }] })
    const auth = await import('@/api/auth')
    await expect(auth.entrarComCredenciais('a@b.co', 'x')).rejects.toThrow('senha-incorreta')
    await expect(auth.entrarComCredenciais('a@b.co', 'x')).rejects.toThrow('bloqueada')
    expect(auth.autenticado()).toBe(false)
  })

  it('API sem o login (404) é dito com clareza; rede fora vira TypeError', async () => {
    simularApi({})
    const auth = await import('@/api/auth')
    await expect(auth.entrarComCredenciais('a@b.co', 'x')).rejects.toThrow('api-sem-login')
    vi.stubGlobal('fetch', vi.fn(async () => { throw new Error('offline') }))
    await expect(auth.entrarComCredenciais('a@b.co', 'x')).rejects.toBeInstanceOf(TypeError)
  })
})

describe('cadastro', () => {
  it('cria a conta e já entra', async () => {
    const chamadas = simularApi({ '/v1/auth/cadastro': { status: 201, corpo: { token: 'novo', token_renovacao: 'r1', expira_em_segundos: 900 } } })
    const auth = await import('@/api/auth')
    await auth.cadastrar('Nova@Pessoa.com', 'uma-senha-boa')
    expect(chamadas[0].corpo).toEqual({ email: 'nova@pessoa.com', senha: 'uma-senha-boa' })
    expect(auth.contaAtual()).toBe('nova@pessoa.com')
  })

  it('e-mail repetido e senha fraca trazem o motivo', async () => {
    simularApi({ '/v1/auth/cadastro': [
      { status: 409, corpo: { codigo: 'email_ja_cadastrado' } },
      { status: 422, corpo: { codigo: 'senha_fraca', mensagem: 'Use pelo menos 8 caracteres.' } },
    ] })
    const auth = await import('@/api/auth')
    await expect(auth.cadastrar('a@b.co', 'x')).rejects.toThrow('email-existe')
    const erro = await auth.cadastrar('a@b.co', 'x').catch((e) => e)
    expect(erro.message).toBe('senha_fraca')
    expect(erro.detalhe).toBe('Use pelo menos 8 caracteres.')
  })
})

describe('renovação e saída', () => {
  it('renovar troca o token de renovação (uso único) e mantém a conta', async () => {
    const chamadas = simularApi({ '/v1/auth/entrar': sessaoApi('t1', 'r1'), '/v1/auth/renovar': sessaoApi('t2', 'r2') })
    const auth = await import('@/api/auth')
    await auth.entrarComCredenciais('a@b.co', 'x')
    expect(await auth.renovar()).toBe(true)
    expect(chamadas[1].corpo).toEqual({ token_renovacao: 'r1' })
    expect(auth.token()).toBe('t2')
    expect(auth.contaAtual()).toBe('a@b.co')
  })

  it('renovação recusada não mantém sessão falsa e devolve false', async () => {
    simularApi({ '/v1/auth/entrar': sessaoApi(), '/v1/auth/renovar': { status: 401, corpo: {} } })
    const auth = await import('@/api/auth')
    await auth.entrarComCredenciais('a@b.co', 'x')
    expect(await auth.renovar()).toBe(false)
  })

  it('sair apaga a sessão local e revoga o token na API', async () => {
    const chamadas = simularApi({ '/v1/auth/entrar': sessaoApi('t1', 'r1'), '/v1/auth/sair': { status: 204 } })
    const auth = await import('@/api/auth')
    await auth.entrarComCredenciais('a@b.co', 'x')
    auth.sair()
    expect(auth.autenticado()).toBe(false)
    await vi.waitFor(() => expect(chamadas.map((c) => c.url)).toContain('/v1/auth/sair'))
    expect(chamadas.at(-1)?.corpo).toEqual({ token_renovacao: 'r1' })
  })

  it('conta de seed do painel de DEV renova pelo token de DEV (sem token de renovação)', async () => {
    const chamadas = simularApi({ '/dev/token': { status: 200, corpo: { token: 'dev' } } })
    const auth = await import('@/api/auth')
    await auth.entrarDev('dev-2')
    expect(await auth.renovar()).toBe(true)
    expect(chamadas.every((c) => c.url === '/dev/token')).toBe(true)
  })
})

describe('recuperação de senha', () => {
  it('devolve o código do modo local e redefine com ele', async () => {
    const chamadas = simularApi({
      '/v1/auth/esqueci-senha': { status: 202, corpo: { aceito: true, token_dev: 'cod' } },
      '/v1/auth/redefinir-senha': { status: 204 },
    })
    const auth = await import('@/api/auth')
    expect(await auth.esquecerSenha(' A@B.co ')).toBe('cod')
    expect(chamadas[0].corpo).toEqual({ email: 'a@b.co' })
    await auth.redefinirSenha('cod', 'senha-nova-123')
    expect(chamadas[1].corpo).toEqual({ token: 'cod', senha: 'senha-nova-123' })
  })

  it('fora do local não há código na resposta', async () => {
    simularApi({ '/v1/auth/esqueci-senha': { status: 202, corpo: { aceito: true, token_dev: null } } })
    const auth = await import('@/api/auth')
    expect(await auth.esquecerSenha('a@b.co')).toBeNull()
  })

  it('código inválido ou expirado traz a explicação da API', async () => {
    simularApi({ '/v1/auth/redefinir-senha': { status: 422, corpo: { codigo: 'token_invalido', mensagem: 'Este link expirou ou já foi usado. Peça outro.' } } })
    const auth = await import('@/api/auth')
    const erro = await auth.redefinirSenha('x', 'senha-nova-123').catch((e) => e)
    expect(erro.message).toBe('token_invalido')
    expect(erro.detalhe).toContain('expirou')
  })
})
