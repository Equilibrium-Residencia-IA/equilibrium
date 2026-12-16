// Texto de exibição para enums do contrato. Os rótulos de emoção chegam em inglês (classificador); aqui só traduzimos.
import type { CategoriaMomento } from '@/api/tipos'

export const CATEGORIAS: Record<CategoriaMomento, string> = {
  trabalho_estudos: 'Trabalho e estudos',
  relacoes: 'Relações',
  corpo_saude: 'Corpo e saúde',
  rotina_lazer: 'Rotina e lazer',
  outro: 'Outro',
}
export const nomeCategoria = (c: string): string => (CATEGORIAS as Record<string, string>)[c] ?? c

const EMOCOES: Record<string, string> = {
  anger: 'Raiva', disgust: 'Nojo', fear: 'Medo', joy: 'Alegria', sadness: 'Tristeza', surprise: 'Surpresa', neutral: 'Neutro',
}
export const nomeEmocao = (e: string): string => EMOCOES[e] ?? e

export const ORIGENS: Record<string, string> = { onboarding: 'Anamnese', chat: 'Conversa', edicao_direta: 'Edição direta' }
// `tipo` de memória é texto livre na API (sem enum: lacuna L-07). Valores que o backend e o seed realmente usam:
export const TIPOS_MEMORIA: Record<string, string> = {
  preferencia: 'Preferência',
  identificacao: 'Identificação',
  limite: 'Limite',
  contexto: 'Contexto',
  objetivo_contexto: 'Objetivo',
  identificacao_preferencia: 'Identificação e preferência',
  pessoas_rede_apoio: 'Rede de apoio',
}
export const TIPOS_PARA_CRIAR = ['preferencia', 'identificacao', 'limite', 'contexto'] as const
export const nomeTipoMemoria = (t: string): string => TIPOS_MEMORIA[t] ?? t.replace(/_/g, ' ')
