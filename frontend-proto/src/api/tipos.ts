// Tipos do contrato: gerados de /openapi.json (npm run sync:api). Aqui só apelidos legíveis.
import type { components } from './schema'

type S = components['schemas']
export type Conta = S['ContaResposta']
export type Conversa = S['ConversaResposta']
export type ChatAtivo = S['ChatAtivoResposta']
export type Mensagem = S['MensagemResposta']
export type Turno = S['TurnoResposta']
export type Efeito = S['EfeitoResposta']
export type Apoio = S['ApoioResposta']
export type Unidade = S['UnidadeResposta']
export type Momento = S['MomentoResposta']
export type EditarMomento = S['EditarMomentoRequest']
export type Memoria = S['MemoriaResposta']
export type EditarMemoria = S['EditarMemoriaRequest']
export type CriarMemoria = S['CriarMemoriaRequest']
export type Relatorio = S['RelatorioResposta']
export type Limites = S['LimitesResposta']
export type Onboarding = S['OnboardingResposta']
export type CampoOnboarding = S['CampoResposta']
export type RespostaCampo = S['RespostaCampo']
export type Exportacao = S['ExportacaoResposta']
export type Consentimentos = S['ConsentimentosResposta']

export type Pagina<T> = { itens?: T[]; proximo_cursor?: string | null }
export type CategoriaMomento = Momento['categoria']
