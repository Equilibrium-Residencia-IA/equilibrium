import { textoDoErro } from './mensagens'

/** Erro devolvido pela API no formato da spec: codigo, mensagem e request_id. */
export class ApiError extends Error {
  readonly status: number
  readonly codigo: string
  readonly requestId: string
  readonly corpo: Record<string, unknown>
  readonly esperarSegundos: number | null

  constructor(status: number, corpo: Record<string, unknown>, requestId: string, esperarSegundos: number | null = null) {
    const codigo = typeof corpo.codigo === 'string' ? corpo.codigo : ''
    super(textoDoErro(status, codigo))
    this.name = 'ApiError'
    this.status = status
    this.codigo = codigo
    this.requestId = String(corpo.request_id || requestId || '')
    this.corpo = corpo
    this.esperarSegundos = esperarSegundos
  }
}

/** Falha de rede (sem internet, API fora do ar). Diferente de erro do servidor. */
export class RedeError extends Error {
  constructor() {
    super('Sem internet agora. O que você digitou foi mantido.')
    this.name = 'RedeError'
  }
}

export const ehApiError = (e: unknown): e is ApiError => e instanceof ApiError
export const ehRedeError = (e: unknown): e is RedeError => e instanceof RedeError
