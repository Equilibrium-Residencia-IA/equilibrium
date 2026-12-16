// Datas de calendário no fuso IANA (§1): início e fim inclusivos. O relógio pode ser simulado pelo painel de dev.
import { registro } from '@/dev/registro'

export const fusoDoNavegador = (): string => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
export const fusoEmUso = (): string => (registro.relogio.ativo ? registro.relogio.fuso : fusoDoNavegador())

export function agora(): Date {
  const r = registro.relogio
  if (!r.ativo || !r.data) return new Date()
  return new Date(`${r.data}T${r.hora || '12:00'}:00`)
}

/** YYYY-MM-DD do instante, no fuso pedido. */
export function dataNoFuso(instante: Date, fuso: string = fusoEmUso()): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: fuso, year: 'numeric', month: '2-digit', day: '2-digit' }).format(instante)
}

export function hoje(): string {
  const r = registro.relogio
  return r.ativo && r.data ? r.data : dataNoFuso(new Date())
}

/** Soma dias a uma data de calendário (sem passar por fuso: aritmética de calendário em UTC). */
export function somarDias(data: string, dias: number): string {
  const [a, m, d] = data.split('-').map(Number)
  const t = new Date(Date.UTC(a, m - 1, d + dias))
  return t.toISOString().slice(0, 10)
}

export interface Periodo { inicio: string; fim: string }

/** "Últimos N dias": hoje e os N-1 anteriores (inclusivo nas duas pontas). */
export const ultimosDias = (n: number): Periodo => ({ inicio: somarDias(hoje(), -(n - 1)), fim: hoje() })

export function esteMes(): Periodo {
  const h = hoje()
  return { inicio: `${h.slice(0, 8)}01`, fim: h }
}

export const diasNoPeriodo = (p: Periodo): number =>
  Math.round((Date.parse(`${p.fim}T00:00:00Z`) - Date.parse(`${p.inicio}T00:00:00Z`)) / 86_400_000) + 1

const MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']

/** 2026-12-09 -> "09 dez 2026" */
export function dataCurta(d?: string | null): string {
  if (!d) return 'Sem data'
  const [a, m, dia] = d.slice(0, 10).split('-')
  return `${dia} ${MESES[Number(m) - 1]} ${a}`
}

/** 2026-12-09 -> "09/12" */
export const diaMes = (d?: string | null): string => (d ? `${d.slice(8, 10)}/${d.slice(5, 7)}` : '')
/** 2026-12-09 -> "09/12/2026" */
export const dataBR = (d?: string | null): string => (d ? `${d.slice(8, 10)}/${d.slice(5, 7)}/${d.slice(0, 4)}` : '')
