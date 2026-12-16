// Modo "backend remoto" (VITE_BACKEND=remoto): o frontend local conversa com a API publicada do time (integration/backend-v2), cujo
// contrato difere um pouco da API local: rotas e campos de login, formulário `checkin-v1` e SEM consentimento nem /v1/limites.
// Tudo que difere fica neste arquivo e em `auth.ts`; as telas continuam falando o contrato local.
import type { CampoOnboarding, Consentimentos, Onboarding, RespostaCampo } from './tipos'

export const REMOTO = import.meta.env.VITE_BACKEND === 'remoto'

// ---- formulário de "construção de perfil" (checkin-v1) -> formato que a tela de Anamnese já renderiza
interface CampoRemoto { campo_id: string; chave_semantica?: string; tipo: string; regras?: { rotulo?: string; opcoes?: string[]; max_caracteres?: number; obrigatorio?: boolean } }
interface OnboardingRemoto { versao_formulario: string; campos?: CampoRemoto[]; respostas?: Record<string, unknown> }

export function onboardingDoRemoto(r: OnboardingRemoto): Onboarding {
  const campos = (r.campos ?? []).map((c, i): CampoOnboarding => {
    const opcoes = c.regras?.opcoes ?? []
    return {
      campo_id: c.campo_id,
      chave_semantica: `onboarding.${c.chave_semantica ?? c.campo_id}`,
      tipo: (c.tipo === 'opcao' ? 'opcao' : 'texto') as CampoOnboarding['tipo'],
      pergunta: c.regras?.rotulo ?? c.campo_id,
      obrigatorio: false,
      sensivel: false,
      ordem: i + 1,
      // o valor de uma opção no remoto é o próprio texto dela
      regras: c.tipo === 'opcao'
        ? { opcoes, rotulos: Object.fromEntries(opcoes.map((o) => [o, o])) }
        : { max_caracteres: c.regras?.max_caracteres ?? 200 },
    }
  })
  return { versao_formulario: r.versao_formulario, campos, respostas: (r.respostas ?? {}) as Onboarding['respostas'] }
}

/** O remoto só aceita `valor` e `revisao_esperada` por campo (sem texto livre). */
export function respostasParaORemoto(respostas: Record<string, RespostaCampo>): Record<string, { valor: unknown; revisao_esperada: number | null }> {
  return Object.fromEntries(Object.entries(respostas).map(([id, r]) => [id, { valor: r.valor, revisao_esperada: r.revisao_esperada ?? null }]))
}

// ---- termos: o backend remoto não tem /v1/me/consentimentos; o aceite fica só neste navegador (por conta)
const FINALIDADES = ['termos_e_privacidade', 'dados_de_saude']
const VERSAO = 'termos-v1'
const chaveAceite = (conta: string | null) => `eq.aceite-local.${conta ?? ''}`

export function consentimentoLocal(conta: string | null): Consentimentos {
  let em: string | null = null
  try { em = localStorage.getItem(chaveAceite(conta)) } catch { /* sem storage: pede de novo */ }
  return {
    versao_vigente: VERSAO,
    finalidades_exigidas: FINALIDADES,
    itens: em ? FINALIDADES.map((f) => ({ finalidade: f, versao: VERSAO, aceito_em: em! })) : [],
    completo: em !== null,
  } as unknown as Consentimentos
}

export function aceitarLocal(conta: string | null): Consentimentos {
  try { localStorage.setItem(chaveAceite(conta), new Date().toISOString()) } catch { /* idem */ }
  return consentimentoLocal(conta)
}
