// ÚNICO módulo de autenticação do cliente. Login próprio da API (`/v1/auth/*`): e-mail e senha, acesso de 15 min e token de
// renovação de uso único. O token de DEV (POST /dev/token, só com ENVIRONMENT=local) continua só para o painel de desenvolvedor.
// Tudo fica em sessionStorage (some ao fechar a aba), nunca em localStorage. A senha nunca é guardada.

const CHAVE = 'eq.sessao'
const BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')
/** API remota (integration/backend-v2): login em /v1/auth/login e tokens `access_token`/`refresh_token`. */
const REMOTO = import.meta.env.VITE_BACKEND === 'remoto'
const ROTA_ENTRAR = REMOTO ? '/v1/auth/login' : '/v1/auth/entrar'

export const CONTAS_SEED = ['dev-1', 'dev-2'] as const

/** Atalho do modo local: conta de seed com e-mail e senha REAIS na API (criada pelo `semear.py`, só em ENVIRONMENT=local).
 *  Sobrescreva no .env do frontend se quiser. */
export const LOGIN_LOCAL = {
  email: (import.meta.env.VITE_LOGIN_LOCAL_EMAIL as string | undefined) || 'voce@local.dev',
  senha: (import.meta.env.VITE_LOGIN_LOCAL_SENHA as string | undefined) || 'equilibrium',
  conta: 'dev-1' as ContaSeed,
}
export type ContaSeed = (typeof CONTAS_SEED)[number]

/** `conta` é só o rótulo da sessão (e-mail ou nome da conta de seed): serve de chave para preferências locais. */
interface Sessao { token: string; conta: string; renovacao?: string }

function ler(): Sessao | null {
  try {
    const bruto = sessionStorage.getItem(CHAVE)
    return bruto ? (JSON.parse(bruto) as Sessao) : null
  } catch {
    return null
  }
}
const gravar = (s: Sessao): void => sessionStorage.setItem(CHAVE, JSON.stringify(s))

export const token = (): string | null => ler()?.token ?? null
export const contaAtual = (): string | null => ler()?.conta ?? null
export const autenticado = (): boolean => token() !== null

/** Falha de login/cadastro/recuperação com um código estável (`message`) e, quando a API explica, o texto dela. */
export class LoginIndisponivel extends Error {
  readonly detalhe: string
  constructor(codigo: string, detalhe = '') {
    super(codigo)
    this.detalhe = detalhe
  }
}

interface SessaoApi { token: string; token_renovacao: string }

/** Normaliza a resposta de sessão das duas APIs para {token, token_renovacao}. */
function lerSessao(r: Record<string, unknown> | null): SessaoApi | null {
  if (!r) return null
  const token = (r.token ?? r.access_token) as string | undefined
  const renov = (r.token_renovacao ?? r.refresh_token) as string | undefined
  return token ? { token, token_renovacao: renov ?? '' } : null
}
const corpoRenovacao = (t: string) => (REMOTO ? { refresh_token: t } : { token_renovacao: t })

async function chamarAuth<T>(caminho: string, corpo: unknown): Promise<T | null> {
  let r: Response
  try {
    r = await fetch(`${BASE}${caminho}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corpo) })
  } catch {
    throw new TypeError('rede')
  }
  const texto = await r.text()
  const dados = texto ? (JSON.parse(texto) as Record<string, unknown>) : null
  if (r.ok) return dados as T | null
  const codigo = typeof dados?.codigo === 'string' ? dados.codigo : ''
  const mensagem = typeof dados?.mensagem === 'string' ? dados.mensagem : ''
  if (r.status === 401) throw new LoginIndisponivel('senha-incorreta', mensagem)
  if (r.status === 429) throw new LoginIndisponivel('bloqueada', mensagem)
  if (r.status === 409) throw new LoginIndisponivel('email-existe', mensagem)
  if (r.status === 404) throw new LoginIndisponivel('api-sem-login')
  if (r.status === 422) throw new LoginIndisponivel(codigo || 'validacao', mensagem)
  throw new LoginIndisponivel(`http-${r.status}`)
}

async function abrirSessao(rota: string, corpo: unknown, rotulo: string): Promise<void> {
  const r = lerSessao(await chamarAuth<Record<string, unknown>>(rota, corpo))
  if (!r) throw new LoginIndisponivel('sem-token')
  gravar({ token: r.token, renovacao: r.token_renovacao || undefined, conta: rotulo })
}

const normalizar = (email: string): string => email.trim().toLowerCase()

/** Entra com e-mail e senha. */
export const entrarComCredenciais = (email: string, senha: string): Promise<void> =>
  abrirSessao(ROTA_ENTRAR, { email: normalizar(email), senha }, normalizar(email))

/** Cria a conta e já entra. */
export const cadastrar = (email: string, senha: string): Promise<void> =>
  abrirSessao('/v1/auth/cadastro', { email: normalizar(email), senha }, normalizar(email))

/** Pede a redefinição. Em `local` a API devolve o código (`token_dev`) no lugar do e-mail, que ainda não é enviado. */
export async function esquecerSenha(email: string): Promise<string | null> {
  const r = await chamarAuth<{ token_dev?: string | null }>('/v1/auth/esqueci-senha', { email: normalizar(email) })
  return r?.token_dev ?? null
}

export async function redefinirSenha(codigo: string, senha: string): Promise<void> {
  await chamarAuth('/v1/auth/redefinir-senha', { token: codigo, senha })
}

async function pedirTokenDev(conta: string): Promise<string> {
  let r: Response
  try {
    r = await fetch(`${BASE}/dev/token`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ conta }) })
  } catch {
    throw new TypeError('rede')
  }
  if (!r.ok) throw new LoginIndisponivel(r.status === 404 ? 'dev-indisponivel' : `http-${r.status}`)
  const corpo = (await r.json()) as { token?: string }
  if (!corpo.token) throw new LoginIndisponivel('sem-token')
  return corpo.token
}

/** Entra com uma conta de seed pelo token de DEV (painel de desenvolvedor; só com ENVIRONMENT=local). */
export async function entrarDev(conta: string): Promise<void> {
  gravar({ token: await pedirTokenDev(conta), conta })
}

/** Renova o acesso (vale 15 min). Com sessão real usa o token de renovação (uso único, gira a cada uso); sem ele, só
 *  a conta de seed do painel de DEV renova pelo token de DEV. Devolve false se não der. */
export async function renovar(): Promise<boolean> {
  const s = ler()
  if (!s) return false
  try {
    if (s.renovacao) {
      const r = lerSessao(await chamarAuth<Record<string, unknown>>('/v1/auth/renovar', corpoRenovacao(s.renovacao)))
      if (!r) return false
      gravar({ token: r.token, renovacao: r.token_renovacao || s.renovacao, conta: s.conta })
      return true
    }
    if (!(CONTAS_SEED as readonly string[]).includes(s.conta)) return false
    await entrarDev(s.conta)
    return true
  } catch {
    return false
  }
}

/** Sai: revoga o token de renovação na API (sem esperar) e apaga a sessão local. */
export function sair(): void {
  const s = ler()
  sessionStorage.removeItem(CHAVE)
  if (s?.renovacao) void chamarAuth('/v1/auth/sair', corpoRenovacao(s.renovacao)).catch(() => {})
}

/** Segundos até o token expirar (decodifica só o `exp`, sem validar assinatura). */
export function segundosParaExpirar(): number | null {
  const t = token()
  if (!t) return null
  try {
    const exp = JSON.parse(atob(t.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).exp as number
    return Math.round(exp - Date.now() / 1000)
  } catch {
    return null
  }
}

/** Simula expiração (painel de dev): apaga só o token, mantém a conta para o login lembrar quem era. */
export function expirarAgora(): void {
  const s = ler()
  if (s) gravar({ ...s, token: 'expirado' })
}
