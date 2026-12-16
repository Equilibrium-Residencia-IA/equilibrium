// Uma função por rota de /v1 usada pelas telas, tipada pelo OpenAPI gerado.
import { del, get, patch, post, put } from './http'
import * as auth from './auth'
import { REMOTO, aceitarLocal, consentimentoLocal, onboardingDoRemoto, respostasParaORemoto } from './remoto'
import type {
  Apoio, ChatAtivo, Consentimentos, Conta, CriarMemoria, EditarMemoria, EditarMomento, Exportacao, Limites, Memoria, Mensagem, Momento,
  Onboarding, Pagina, Relatorio, RespostaCampo, Turno,
} from './tipos'

export const limites = () => get<Limites>('/v1/limites', { semAuth: true })
export const me = () => get<Conta>('/v1/me')

// chat
export const chatAtivo = () => get<ChatAtivo>('/v1/chat/ativo')
/** Cria o chat ativo (esperada = null, sem confirmação) ou substitui o atual (esperada = id atual, com confirmação explícita). */
export const substituirChat = (conversaEsperada: string | null) =>
  post<{ id: string | null; estado: string }>('/v1/chat/ativo', {
    corpo: { conversa_esperada: conversaEsperada, confirmar_exclusao: conversaEsperada !== null },
  })
export const mensagens = (id: string, cursor?: string | null) =>
  get<Pagina<Mensagem>>(`/v1/chats/${id}/mensagens`, { query: { cursor } })
export const turno = (id: string, mensagem: string, chave: string) =>
  post<Turno>(`/v1/chats/${id}/turnos`, { corpo: { mensagem }, chave })
export const concluirChat = async (id: string, chave: string): Promise<{ estado?: string; mensagens_apagadas: number }> => {
  if (REMOTO) { // sem /concluir no remoto: encerrar = substituir a conversa ativa
    await substituirChat(id)
    return { estado: 'concluida', mensagens_apagadas: 0 }
  }
  return post<{ estado?: string; mensagens_apagadas: number }>(`/v1/chats/${id}/concluir`, { corpo: { confirmar_exclusao: true }, chave })
}
export const desfazer = (acaoId: string) =>
  post<{ acao_id: string | null; estado: string; recurso_id: string; tipo: string }>(`/v1/acoes/${acaoId}/desfazer`)

// apoio próximo (coordenadas só nesta chamada; nada é guardado)
export const apoioProximo = (turnoId: string, latitude: number, longitude: number) =>
  post<Apoio>('/v1/apoio-proximo', { corpo: { turno_id: turnoId, latitude, longitude } })

// momentos
export interface FiltroMomentos { inicio?: string; fim?: string; categoria?: string; cursor?: string | null; limite?: number }
export const momentos = (f: FiltroMomentos) => get<Pagina<Momento>>('/v1/momentos', { query: { ...f } })
export const momento = (id: string) => get<Momento>(`/v1/momentos/${id}`)
export const editarMomento = (id: string, corpo: EditarMomento) => patch<Momento>(`/v1/momentos/${id}`, { corpo })
export const excluirMomento = (id: string, revisao: number) => del<void>(`/v1/momentos/${id}`, { corpo: { revisao } })

// perfil
export const memorias = (estado: 'ativo' | 'arquivado', cursor?: string | null) =>
  get<Pagina<Memoria>>('/v1/perfil/memorias', { query: { estado, cursor } })
export const criarMemoria = (corpo: CriarMemoria) => post<Memoria>('/v1/perfil/memorias', { corpo })
export const editarMemoria = (id: string, corpo: EditarMemoria) => patch<Memoria>(`/v1/perfil/memorias/${id}`, { corpo })
export const excluirMemoria = (id: string, revisao: number) => del<void>(`/v1/perfil/memorias/${id}`, { corpo: { revisao } })
export const onboarding = async (): Promise<Onboarding> =>
  REMOTO ? onboardingDoRemoto(await get('/v1/perfil/onboarding')) : get<Onboarding>('/v1/perfil/onboarding')
export const salvarOnboarding = async (versao: string, respostas: Record<string, RespostaCampo>): Promise<Onboarding> =>
  REMOTO
    ? onboardingDoRemoto(await put('/v1/perfil/onboarding', { corpo: { versao_formulario: versao, respostas: respostasParaORemoto(respostas) } }))
    : put<Onboarding>('/v1/perfil/onboarding', { corpo: { versao_formulario: versao, respostas } })

// relatórios
export const criarRelatorio = (inicio: string, fim: string, sintese: boolean, chave: string) =>
  post<{ relatorio_id: string; estado: Relatorio['estado'] }>('/v1/relatorios', { corpo: { inicio, fim, sintese }, chave })
export const relatorio = (id: string) => get<Relatorio>(`/v1/relatorios/${id}`)
export const relatorios = (cursor?: string | null) => get<Pagina<Relatorio>>('/v1/relatorios', { query: { cursor } })

// consentimento (aceite dos Termos: duas finalidades separadas, por versão do termo)
// (no backend remoto não existe a rota: o aceite fica só neste navegador, por conta)
export const consentimentos = async (): Promise<Consentimentos> =>
  REMOTO ? consentimentoLocal(auth.contaAtual()) : get<Consentimentos>('/v1/me/consentimentos')
export const aceitarConsentimentos = async (versao: string, finalidades: string[]): Promise<Consentimentos> =>
  REMOTO ? aceitarLocal(auth.contaAtual()) : post<Consentimentos>('/v1/me/consentimentos', { corpo: { versao, finalidades } })
export const revogarConsentimento = (finalidade: string) => del<Consentimentos>(`/v1/me/consentimentos/${finalidade}`)

// conta
export const exportarDados = () => post<Exportacao>('/v1/me/exportacoes')
export const excluirConta = () => del<{ estado?: string }>('/v1/me', { corpo: { confirmar_exclusao: true } })
