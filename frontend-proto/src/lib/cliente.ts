// Preferências e simulações SÓ do cliente (a spec não tem contrato para elas). Cada uma é marcada como "mock" na UI.
// Nada aqui contém conversa, coordenadas ou token.
const ler = <T>(k: string, padrao: T): T => {
  try { const b = localStorage.getItem(k); return b ? (JSON.parse(b) as T) : padrao } catch { return padrao }
}
const gravar = (k: string, v: unknown): void => { try { localStorage.setItem(k, JSON.stringify(v)) } catch { /* sem armazenamento */ } }

export const VERSAO_APP = '0.1.0-proto'

// O aceite dos Termos vive na API (`/v1/me/consentimentos`), por conta e por versão do termo; não é mais guardado aqui.

/** Preferência do cliente: a pessoa pulou a anamnese (não insistir). */
export const onboardingPulado = (conta: string): boolean => ler<boolean>(`eq.onboarding.pulado.${conta}`, false)
export const pularOnboarding = (conta: string, v = true): void => gravar(`eq.onboarding.pulado.${conta}`, v)

/** Último período de relatório escolhido (só datas). */
export const ultimoPeriodo = (conta: string): { inicio: string; fim: string; atalho: string } | null =>
  ler(`eq.periodo.${conta}`, null)
export const lembrarPeriodo = (conta: string, p: { inicio: string; fim: string; atalho: string }): void => gravar(`eq.periodo.${conta}`, p)

/** relatorio_id em preparo, para retomar ao reabrir. */
export const relatorioPendente = (conta: string): string | null => ler<string | null>(`eq.relatorio.pendente.${conta}`, null)
export const lembrarRelatorioPendente = (conta: string, id: string | null): void =>
  id ? gravar(`eq.relatorio.pendente.${conta}`, id) : localStorage.removeItem(`eq.relatorio.pendente.${conta}`)

export const apagarDadosDaConta = (conta: string): void => {
  for (const k of Object.keys(localStorage)) if (k.startsWith('eq.') && k.endsWith(`.${conta}`)) localStorage.removeItem(k)
}
