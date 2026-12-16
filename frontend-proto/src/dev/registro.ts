// Estado do painel de desenvolvedor: fora do Pinia para o cliente HTTP poder usá-lo sem ciclo de dependência.
import { reactive } from 'vue'

export interface MetaRequest {
  quando: string
  metodo: string
  caminho: string
  status: number | 'rede'
  requestId: string
  traceId: string
  manifestHash: string
  chave: string
  ms: number
  corpo: unknown
  simulando: string[]
}

export interface Relogio {
  ativo: boolean
  data: string // YYYY-MM-DD
  hora: string // HH:MM
  fuso: string // IANA
}

export const registro = reactive({
  aberto: false,
  /** null = ainda não sabemos; true quando a API devolveu cabeçalhos de depuração ou o /dev/token existe. */
  modoLocal: null as boolean | null,
  ultimo: null as MetaRequest | null,
  historico: [] as MetaRequest[],
  simulacoes: [] as string[],
  relogio: { ativo: false, data: '', hora: '12:00', fuso: 'America/Sao_Paulo' } as Relogio,
  forcarOffline: false,
  /** Renova o token de DEV sozinho num 401 (conforto no teste). Desligue para exercitar o fluxo de sessão expirada. */
  renovarSozinho: true,
})

// `dados` (exportação da conta) também fica fora do painel: é conteúdo pessoal, mesmo sintético.
const CAMPOS_SECRETOS = /token|authorization|senha|password|^dados$/i

/** Copia o corpo sem tokens (o painel nunca mostra credenciais). */
export function semSegredos(valor: unknown): unknown {
  if (Array.isArray(valor)) return valor.map(semSegredos)
  if (valor && typeof valor === 'object') {
    return Object.fromEntries(
      Object.entries(valor).map(([k, v]) => [k, CAMPOS_SECRETOS.test(k) ? '«omitido»' : semSegredos(v)]),
    )
  }
  return valor
}

export function anotar(meta: MetaRequest): void {
  registro.ultimo = meta
  registro.historico = [meta, ...registro.historico].slice(0, 25)
}
