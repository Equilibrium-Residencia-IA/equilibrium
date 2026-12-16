import { defineStore } from 'pinia'
import * as api from '@/api/endpoints'
import { ApiError, RedeError } from '@/api/erros'
import { novaChave } from '@/api/http'
import type { Efeito, Mensagem } from '@/api/tipos'

export type ItemChat =
  | { id: string; tipo: 'msg'; papel: 'usuario' | 'assistente'; texto: string }
  | { id: string; tipo: 'efeito'; efeito: Efeito; criadoEm: number; estado: 'ativo' | 'desfazendo' | 'desfeito' | 'conflito' }
  | { id: string; tipo: 'erro'; variante: 'servidor' | 'rede' | 'reconciliando' | 'limite' | 'sessao' | 'recusa'; texto: string; requestId?: string; podeRepetir: boolean; novaChave?: boolean }
  | { id: string; tipo: 'alerta'; turnoId: string; apoio: boolean }

interface Tentativa { texto: string; chave: string; turnoId?: string }

const dorme = (ms: number) => new Promise<void>((r) => setTimeout(r, ms))
let seq = 0
const uid = () => `l${++seq}`

/** Chat ativo. Cada tentativa lógica de turno tem UMA Idempotency-Key, reusada em retries; texto novo = chave nova. */
export const useChat = defineStore('chat', {
  state: () => ({
    conversaId: null as string | null,
    itens: [] as ItemChat[],
    carregando: false,
    enviando: false,
    rascunho: '',
    tentativa: null as Tentativa | null,
    cursorAnterior: null as string | null,
    /** turno do último alerta (leva ao Apoio). */
    turnoDoAlerta: null as string | null,
    /** Escolha de "pequena ação" (só cliente, sem contrato). */
    pequenaAcao: null as string | null,
    cancelado: false,
    /** turno_id da última falha técnica: se a MESMA chave falhar de novo no mesmo turno, a falha é terminal. */
    turnoFalho: null as string | null,
  }),
  getters: {
    temConversa: (s) => s.conversaId !== null,
    pendente: (s) => s.tentativa !== null,
  },
  actions: {
    reiniciar() {
      this.cancelado = true
      this.$reset()
    },

    /** Carrega o chat ativo do servidor; mantém uma tentativa não confirmada (ex.: sessão expirou no meio). */
    async carregar() {
      this.carregando = true
      this.cancelado = false
      try {
        const r = await api.chatAtivo()
        const conv = r.conversa
        this.conversaId = conv?.id ?? null
        this.cursorAnterior = r.proximo_cursor ?? null
        this.itens = (r.mensagens ?? []).map(this.deMensagem)
        if (this.tentativa) {
          this.itens.push({ id: uid(), tipo: 'msg', papel: 'usuario', texto: this.tentativa.texto })
          this.itens.push({ id: uid(), tipo: 'erro', variante: 'servidor', texto: 'Sua mensagem não foi perdida. Toque em tentar de novo.', podeRepetir: true })
        }
      } finally {
        this.carregando = false
      }
    },

    deMensagem(m: Mensagem): ItemChat {
      return { id: m.id ?? uid(), tipo: 'msg', papel: m.papel, texto: m.texto }
    },

    async maisAntigas() {
      if (!this.conversaId || !this.cursorAnterior) return
      const p = await api.mensagens(this.conversaId, this.cursorAnterior)
      const novas = (p.itens ?? []).map(this.deMensagem)
      const ids = new Set(this.itens.map((i) => i.id))
      this.itens = [...novas.filter((n) => !ids.has(n.id)), ...this.itens]
      this.cursorAnterior = p.proximo_cursor ?? null
    },

    async iniciar() {
      const c = await api.substituirChat(null)
      this.conversaId = c.id
      this.itens = []
      this.cursorAnterior = null
    },

    /** Envia uma mensagem nova (chave nova). */
    async enviar(texto: string) {
      const t = texto.trim()
      if (!t || this.enviando) return
      if (!this.conversaId) await this.iniciar()
      this.tentativa = { texto: t, chave: novaChave() }
      this.rascunho = ''
      this.itens.push({ id: uid(), tipo: 'msg', papel: 'usuario', texto: t })
      await this.executar()
    },

    /** "Tentar de novo": MESMA chave e mesmo texto (idempotência). Remove o cartão de erro anterior. */
    async repetir() {
      if (!this.tentativa || this.enviando) return
      this.itens = this.itens.filter((i) => i.tipo !== 'erro')
      await this.executar()
    },

    /** Chave NOVA para o mesmo texto: só depois de a falha se repetir e por ação explícita. */
    async enviarComoNova() {
      if (!this.tentativa || this.enviando) return
      this.tentativa = { ...this.tentativa, chave: novaChave() }
      this.turnoFalho = null
      this.itens = this.itens.filter((i) => i.tipo !== 'erro')
      await this.executar()
    },

    async executar() {
      const t = this.tentativa
      if (!t || !this.conversaId) return
      this.enviando = true
      let espera = 1500
      try {
        for (let tentativas = 0; ; tentativas++) {
          try {
            const r = await api.turno(this.conversaId, t.texto, t.chave)
            this.aplicar(r.estado, r.resposta, r.efeitos ?? [], r.turno_id, r.apoio_proximo_disponivel === true)
            this.tentativa = null
            return
          } catch (e) {
            const retomar = this.tratarErro(e)
            // Reconciliação: a spec manda repetir sozinho com espera crescente (mesma chave).
            if (retomar !== 'esperar' || tentativas >= 5 || this.cancelado) return
            await dorme(espera)
            espera = Math.min(espera * 2, 12_000)
            this.itens = this.itens.filter((i) => !(i.tipo === 'erro' && i.variante === 'reconciliando'))
          }
        }
      } finally {
        this.enviando = false
      }
    },

    /** Mostra primeiro os cartões de gravação confirmada e só depois a fala do assistente (como no mockup). */
    aplicar(estado: string, resposta: string, efeitos: Efeito[], turnoId: string | null, apoio: boolean) {
      if (estado === 'respondido') for (const e of efeitos) this.adicionarEfeito(e)
      this.itens.push({ id: uid(), tipo: 'msg', papel: 'assistente', texto: resposta })
      if (estado === 'interrompido_por_risco' && turnoId) {
        this.turnoDoAlerta = turnoId
        this.itens.push({ id: uid(), tipo: 'alerta', turnoId, apoio })
      }
      if (estado === 'triagem_indisponivel') this.turnoDoAlerta = null
    },

    /** Um cartão por gravação CONFIRMADA. O mesmo efeito pode vir no 503 e de novo no recibo final (mesma chave): não duplica. */
    adicionarEfeito(e: Efeito) {
      if (e.acao_id && this.itens.some((i) => i.tipo === 'efeito' && i.efeito.acao_id === e.acao_id)) return
      this.itens.push({ id: uid(), tipo: 'efeito', efeito: e, criadoEm: Date.now(), estado: 'ativo' })
    },

    /** Devolve 'esperar' quando o erro pede repetição automática. */
    tratarErro(e: unknown): 'esperar' | 'parar' {
      if (e instanceof RedeError) {
        this.itens.push({ id: uid(), tipo: 'erro', variante: 'rede', texto: 'Sem internet agora. Sua mensagem foi mantida. Tente de novo quando voltar.', podeRepetir: true })
        return 'parar'
      }
      if (e instanceof ApiError) {
        const confirmados = ((e.corpo.efeitos as Efeito[] | undefined) ?? []).filter(Boolean)
        for (const ef of confirmados) this.adicionarEfeito(ef)
        if (e.codigo === 'turno_em_reconciliacao' || e.codigo === 'turno_em_processamento') {
          this.itens.push({ id: uid(), tipo: 'erro', variante: 'reconciliando', texto: 'Estamos confirmando o que foi salvo…', requestId: e.requestId, podeRepetir: false })
          return 'esperar'
        }
        if (e.status === 401) {
          this.itens.push({ id: uid(), tipo: 'erro', variante: 'sessao', texto: 'Sua sessão terminou. Entre de novo: sua mensagem continua aqui.', podeRepetir: false })
          return 'parar'
        }
        if (e.status === 429) {
          const s = e.esperarSegundos
          this.itens.push({ id: uid(), tipo: 'erro', variante: 'limite', texto: s ? `Muitas tentativas. Aguarde ${s} s e tente de novo.` : e.message, podeRepetir: true })
          return 'parar'
        }
        if (e.status === 422 || e.status === 404) {
          // Recusa sem efeito no servidor: a mesma chave não ajuda; a pessoa precisa editar.
          this.tentativa = null
          this.itens.push({ id: uid(), tipo: 'erro', variante: 'recusa', texto: e.message, requestId: e.requestId, podeRepetir: false })
          return 'parar'
        }
        // turno_falhou é terminal no servidor: repetir com a mesma chave devolve a mesma falha. Na 2ª vez oferecemos uma
        // chave nova, só por ação explícita da pessoa (pode duplicar se algo já tinha sido salvo).
        const turnoId = typeof e.corpo.turno_id === 'string' ? e.corpo.turno_id : null
        const repetiu = e.codigo === 'turno_falhou' && !!turnoId && turnoId === this.turnoFalho
        if (e.codigo === 'turno_falhou') this.turnoFalho = turnoId
        this.itens.push({ id: uid(), tipo: 'erro', variante: 'servidor', requestId: e.requestId, podeRepetir: !repetiu, novaChave: repetiu,
          texto: repetiu ? 'Continuo sem conseguir responder essa mensagem. Se quiser, envie de novo como uma nova mensagem.' : e.message })
        return 'parar'
      }
      throw e
    },

    async desfazer(itemId: string) {
      const item = this.itens.find((i) => i.id === itemId)
      if (!item || item.tipo !== 'efeito' || !item.efeito.acao_id || item.estado !== 'ativo') return
      item.estado = 'desfazendo'
      try {
        const r = await api.desfazer(item.efeito.acao_id)
        item.estado = r.estado === 'desfeita' ? 'desfeito' : 'ativo'
      } catch (e) {
        // 409: a janela passou ou o item mudou depois. Nunca sobrescrever em silêncio.
        item.estado = e instanceof ApiError && e.status === 409 ? 'conflito' : 'ativo'
        if (!(e instanceof ApiError && e.status === 409)) throw e
      }
    },

    async substituir() {
      const c = await api.substituirChat(this.conversaId)
      this.conversaId = c.id
      this.itens = []
      this.tentativa = null
      this.turnoDoAlerta = null
      this.cursorAnterior = null
    },

    /** Conclui (apaga a conversa na hora, decisão de produto). Mesma chave em retries. */
    async concluir(chave: string) {
      if (!this.conversaId) return { mensagens_apagadas: 0 }
      const r = await api.concluirChat(this.conversaId, chave)
      this.conversaId = null
      this.itens = []
      this.tentativa = null
      this.turnoDoAlerta = null
      this.cursorAnterior = null
      return r
    },
  },
})
