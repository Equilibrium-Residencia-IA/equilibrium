// Cliente HTTP único. Só fala com /v1 (e /dev/token via auth.ts). Responsabilidades: Authorization, Idempotency-Key,
// ganchos de simulação (X-Debug-Simulate, só local), erros no formato da spec, rede ≠ servidor e registro para o painel dev.
import * as auth from './auth'
import { ApiError, RedeError } from './erros'
import { anotar, registro, semSegredos } from '@/dev/registro'

const BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')

type Metodo = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
export interface Opcoes {
  corpo?: unknown
  query?: Record<string, string | number | boolean | null | undefined>
  /** Idempotency-Key da tentativa lógica. Reuse em retries. */
  chave?: string
  /** Rotas públicas (limites, saúde). */
  semAuth?: boolean
  sinal?: AbortSignal
}

/** Chamado quando a sessão não pode ser recuperada (401): o roteador leva ao login preservando o rascunho. */
let aoExpirarSessao: () => void = () => {}
export const definirAoExpirarSessao = (fn: () => void): void => { aoExpirarSessao = fn }

const uuid = (): string => crypto.randomUUID()
export const novaChave = uuid

function montarUrl(caminho: string, query?: Opcoes['query']): string {
  const u = new URL(`${BASE}${caminho}`, window.location.origin)
  for (const [k, v] of Object.entries(query ?? {})) if (v !== undefined && v !== null && v !== '') u.searchParams.set(k, String(v))
  return BASE ? u.toString() : `${u.pathname}${u.search}`
}

async function uma<T>(metodo: Metodo, caminho: string, o: Opcoes, requestId: string): Promise<{ dados: T; status: number }> {
  const headers: Record<string, string> = { 'X-Request-Id': requestId, Accept: 'application/json' }
  if (o.corpo !== undefined) headers['Content-Type'] = 'application/json'
  if (!o.semAuth) {
    const t = auth.token()
    if (t) headers.Authorization = `Bearer ${t}`
  }
  if (o.chave) headers['Idempotency-Key'] = o.chave
  if (registro.simulacoes.length) headers['X-Debug-Simulate'] = registro.simulacoes.join(',')

  const inicio = performance.now()
  const meta = (status: number | 'rede', r?: Response, corpo?: unknown) =>
    anotar({
      quando: new Date().toISOString(),
      metodo,
      caminho,
      status,
      requestId: r?.headers.get('X-Request-Id') || requestId,
      traceId: r?.headers.get('X-Debug-Trace-Id') || '',
      manifestHash: r?.headers.get('X-Debug-Manifest-Hash') || '',
      chave: o.chave || '',
      ms: Math.round(performance.now() - inicio),
      corpo: semSegredos(corpo),
      simulando: [...registro.simulacoes],
    })

  let r: Response
  try {
    if (registro.forcarOffline) throw new TypeError('offline simulado')
    r = await fetch(montarUrl(caminho, o.query), {
      method: metodo,
      headers,
      body: o.corpo !== undefined ? JSON.stringify(o.corpo) : undefined,
      signal: o.sinal,
    })
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e
    meta('rede')
    throw new RedeError()
  }

  if (r.headers.get('X-Debug-Manifest-Hash') || r.headers.get('X-Debug-Trace-Id')) registro.modoLocal = true
  else if (registro.modoLocal === null) registro.modoLocal = false
  const tipo = r.headers.get('content-type') || ''
  const dados = r.status === 204 || !tipo.includes('json') ? undefined : await r.json().catch(() => undefined)
  meta(r.status, r, dados)

  if (!r.ok) {
    const espera = Number(r.headers.get('Retry-After'))
    throw new ApiError(r.status, (dados as Record<string, unknown>) ?? {}, requestId, Number.isFinite(espera) && espera > 0 ? espera : null)
  }
  return { dados: dados as T, status: r.status }
}

/** Última chamada com Idempotency-Key, para o botão "reenviar com a mesma chave" do painel dev. */
export let ultimaIdempotente: { metodo: Metodo; caminho: string; opcoes: Opcoes } | null = null

export async function chamar<T>(metodo: Metodo, caminho: string, o: Opcoes = {}): Promise<T> {
  if (o.chave) ultimaIdempotente = { metodo, caminho, opcoes: o }
  const requestId = uuid()
  try {
    return (await uma<T>(metodo, caminho, o, requestId)).dados
  } catch (e) {
    if (!(e instanceof ApiError) || e.status !== 401 || o.semAuth) throw e
    // 401: no modo local o token de DEV vence em 15 min; renova uma vez e repete com a MESMA Idempotency-Key.
    if (registro.renovarSozinho && (await auth.renovar())) return (await uma<T>(metodo, caminho, o, uuid())).dados
    aoExpirarSessao()
    throw e
  }
}

export const get = <T>(caminho: string, o?: Opcoes) => chamar<T>('GET', caminho, o)
export const post = <T>(caminho: string, o?: Opcoes) => chamar<T>('POST', caminho, o)
export const put = <T>(caminho: string, o?: Opcoes) => chamar<T>('PUT', caminho, o)
export const patch = <T>(caminho: string, o?: Opcoes) => chamar<T>('PATCH', caminho, o)
export const del = <T>(caminho: string, o?: Opcoes) => chamar<T>('DELETE', caminho, o)
