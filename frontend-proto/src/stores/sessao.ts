import { defineStore } from 'pinia'
import * as auth from '@/api/auth'
import * as api from '@/api/endpoints'
import { ApiError } from '@/api/erros'
import type { Consentimentos } from '@/api/tipos'
import * as cliente from '@/lib/cliente'
import { queryClient } from '@/lib/query'
import { useChat } from './chat'

/** Sessão e identidade mínima. `GET /v1/me` só devolve ids: o nome vem da anamnese (L-02 em PROTOTIPO_LACUNAS.md). */
export const useSessao = defineStore('sessao', {
  state: () => ({
    conta: auth.contaAtual() as string | null,
    usuarioId: null as string | null,
    diarioId: null as string | null,
    nome: null as string | null,
    primeiroAcesso: false,
    carregada: false,
    /** Estado do consentimento na API (`GET /v1/me/consentimentos`). null = ainda não carregado. */
    consentimento: null as Consentimentos | null,
    /** A API respondeu 404: o backend em execução ainda não tem o endpoint (precisa atualizar e reiniciar). */
    consentimentoIndisponivel: false,
  }),
  getters: {
    autenticado: () => auth.autenticado(),
    /** Versão do termo e data (YYYY-MM-DD, fuso local) do aceite mais recente da versão vigente; null se incompleto. */
    aceite(s): { versao: string; em: string } | null {
      const c = s.consentimento
      if (!c?.completo || !c.itens.length) return null
      const maisRecente = c.itens.map((i) => new Date(i.aceito_em)).reduce((a, b) => (b > a ? b : a))
      const p = (n: number) => String(n).padStart(2, '0')
      return { versao: c.versao_vigente, em: `${maisRecente.getFullYear()}-${p(maisRecente.getMonth() + 1)}-${p(maisRecente.getDate())}` }
    },
    termosAceitos: (s): boolean => s.consentimento?.completo === true,
  },
  actions: {
    async entrarDev(conta: string) {
      await auth.entrarDev(conta)
      this.trocarConta(conta)
    },
    async entrarComCredenciais(email: string, senha: string) {
      await auth.entrarComCredenciais(email, senha)
      this.trocarConta(auth.contaAtual())
    },
    async cadastrar(email: string, senha: string) {
      await auth.cadastrar(email, senha)
      this.trocarConta(auth.contaAtual())
    },
    trocarConta(conta: string | null) {
      this.conta = conta
      this.usuarioId = this.diarioId = this.nome = null
      this.consentimento = null
      this.consentimentoIndisponivel = false
      this.carregada = false
      queryClient.clear() // dados de uma conta nunca aparecem em outra (REQ-05)
      useChat().reiniciar()
    },
    /**
     * Registra na API o aceite das duas finalidades da versão vigente do termo (consentimento sensível, §6).
     * Falha de rede ou do servidor sobe como exceção: o aceite NÃO vale até a API confirmar.
     */
    async aceitarTermos() {
      const atual = this.consentimento ?? (await api.consentimentos())
      this.consentimento = await api.aceitarConsentimentos(atual.versao_vigente, atual.finalidades_exigidas)
      this.consentimentoIndisponivel = false
    },
    /** `GET /v1/me/consentimentos`; 404 = backend sem o endpoint (sinaliza em vez de fingir que aceitou). */
    async carregarConsentimento() {
      try {
        this.consentimento = await api.consentimentos()
        this.consentimentoIndisponivel = false
      } catch (e) {
        if (!(e instanceof ApiError && e.status === 404)) throw e
        this.consentimento = null
        this.consentimentoIndisponivel = true
      }
    },
    /** Carrega /me, o consentimento e o nome preferido da anamnese (se houver). */
    async carregar() {
      const [eu, onb] = await Promise.all([api.me(), api.onboarding(), this.carregarConsentimento()])
      this.usuarioId = eu.usuario_id
      this.diarioId = eu.diario_id
      const campo = (onb.campos ?? []).find((c) => c.chave_semantica === 'onboarding.nome_preferido')
      const resp = campo ? (onb.respostas as Record<string, { valor?: unknown }>)[campo.campo_id] : undefined
      this.nome = typeof resp?.valor === 'string' && resp.valor.trim() ? resp.valor.trim() : null
      const respondido = Object.keys(onb.respostas ?? {}).length > 0
      this.primeiroAcesso = !this.termosAceitos || (!respondido && !cliente.onboardingPulado(this.conta ?? ''))
      this.carregada = true
    },
    /** Sai: apaga token, caches e estado local da conversa. */
    sair() {
      auth.sair()
      this.conta = null
      this.usuarioId = this.diarioId = this.nome = null
      this.consentimento = null
      this.consentimentoIndisponivel = false
      this.carregada = false
      queryClient.clear()
      useChat().reiniciar()
    },
  },
})
