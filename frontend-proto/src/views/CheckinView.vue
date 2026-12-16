<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import * as api from '@/api/endpoints'
import { ApiError, ehApiError } from '@/api/erros'
import BolhaChat from '@/components/BolhaChat.vue'
import Botao from '@/components/Botao.vue'
import CabecalhoTela from '@/components/CabecalhoTela.vue'
import CartaoEfeito from '@/components/CartaoEfeito.vue'
import FolhaInferior from '@/components/FolhaInferior.vue'
import LayoutApp from '@/components/LayoutApp.vue'
import { avisar } from '@/lib/toast'
import { queryClient } from '@/lib/query'
import { useChat } from '@/stores/chat'
import { useSessao } from '@/stores/sessao'

const chat = useChat()
const sessao = useSessao()
const router = useRouter()
const lista = ref<HTMLElement | null>(null)
const novaAberta = ref(false)
const trocando = ref(false)
const erroCarga = ref('')
const agoraMs = ref(Date.now())
let relogio: number | undefined

const limites = useQuery({ queryKey: ['limites'], queryFn: api.limites, staleTime: 60_000 })
const maximo = computed(() => limites.data.value?.mensagem_max_caracteres ?? 4000)
const janelaMs = computed(() => (limites.data.value?.desfazer_horas ?? 24) * 3_600_000)
const restante = computed(() => maximo.value - chat.rascunho.length)
const mostrarContador = computed(() => restante.value <= Math.max(200, maximo.value * 0.1))
const podeEnviar = computed(() => !chat.enviando && chat.rascunho.trim().length > 0 && restante.value >= 0)
const digitando = computed(() => chat.enviando && !chat.itens.some((i) => i.tipo === 'erro' && i.variante === 'reconciliando'))
const temMensagens = computed(() => chat.itens.some((i) => i.tipo === 'msg'))
const expirou = (criadoEm: number) => agoraMs.value - criadoEm > janelaMs.value

const saudacao = computed(() => `Oi${sessao.nome ? ', ' + sessao.nome : ''}! O que você quer me contar hoje?`)

function noFim(): boolean {
  const el = lista.value
  return !el || el.scrollHeight - el.scrollTop - el.clientHeight < 80
}
async function rolarSeNoFim(estavaNoFim: boolean) {
  await nextTick()
  if (estavaNoFim && lista.value) lista.value.scrollTop = lista.value.scrollHeight
}

async function carregar() {
  erroCarga.value = ''
  try {
    await chat.carregar()
    await rolarSeNoFim(true)
  } catch (e) {
    erroCarga.value = e instanceof Error ? e.message : 'Não consegui carregar a conversa.'
  }
}

watch(() => chat.itens.length, () => {
  const estava = noFim()
  void rolarSeNoFim(estava || chat.itens[chat.itens.length - 1]?.tipo === 'msg')
})

async function enviar() {
  if (!podeEnviar.value) return
  await chat.enviar(chat.rascunho)
  await queryClient.invalidateQueries({ queryKey: ['chat-ativo'] })
}
function aoTeclar(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); void enviar() }
}
async function desfazer(id: string) {
  try {
    await chat.desfazer(id)
    avisar('Desfeito.')
  } catch (e) {
    avisar(ehApiError(e) ? e.message : 'Não consegui desfazer agora. Tente de novo.')
  }
}
async function substituir() {
  trocando.value = true
  try {
    await chat.substituir()
    novaAberta.value = false
    await queryClient.invalidateQueries({ queryKey: ['chat-ativo'] })
  } catch (e) {
    avisar(e instanceof ApiError && e.status === 409 ? 'A conversa mudou. Recarreguei: tente de novo.' : 'Não consegui começar uma nova conversa. Tente de novo.')
    if (e instanceof ApiError && e.status === 409) { novaAberta.value = false; await carregar() }
  } finally {
    trocando.value = false
  }
}

onMounted(() => { void carregar(); relogio = window.setInterval(() => (agoraMs.value = Date.now()), 30_000) })
onBeforeUnmount(() => { clearInterval(relogio); chat.cancelado = true })
</script>

<template>
  <LayoutApp :nav="false" :rolagem="false">
    <CabecalhoTela titulo="Check-in" voltar-para="/inicio">
      <button v-if="chat.temConversa" type="button" class="chip-btn" @click="novaAberta = true">Nova conversa</button>
    </CabecalhoTela>

    <div v-if="chat.carregando && !chat.itens.length" class="meio"><p class="texto-suave" role="status">Carregando a conversa…</p></div>
    <div v-else-if="erroCarga" class="meio">
      <p class="aviso-caixa erro" role="alert">{{ erroCarga }}</p>
      <Botao @click="carregar">Tentar de novo</Botao>
    </div>
    <div v-else ref="lista" class="lista" role="log" aria-live="polite" aria-label="Conversa">
      <button v-if="chat.cursorAnterior" type="button" class="link-botao" @click="chat.maisAntigas()">Ver mensagens anteriores</button>
      <BolhaChat v-if="!temMensagens" papel="assistente" :texto="saudacao" />

      <template v-for="item in chat.itens" :key="item.id">
        <BolhaChat v-if="item.tipo === 'msg'" :papel="item.papel" :texto="item.texto" />
        <CartaoEfeito v-else-if="item.tipo === 'efeito'" :item="item" :expirou="expirou(item.criadoEm)" @desfazer="desfazer(item.id)" />
        <div v-else-if="item.tipo === 'alerta'" class="cartao pessego pilha anima-entrada" role="group" aria-label="Ajuda agora">
          <strong>Você não precisa passar por isso sozinho(a).</strong>
          <RouterLink :to="{ path: '/apoio', query: { turno: item.turnoId } }" class="cta-apoio">Quero ajuda agora</RouterLink>
        </div>
        <div v-else class="cartao erro-chat pilha anima-entrada" :class="item.variante" :role="item.variante === 'reconciliando' ? 'status' : 'alert'">
          <p>{{ item.texto }}</p>
          <p v-if="item.requestId" class="texto-peq texto-suave">Código: {{ item.requestId }}</p>
          <Botao v-if="item.podeRepetir" variante="secundario" :bloco="false" :desabilitado="chat.enviando" @click="chat.repetir()">Tentar de novo</Botao>
          <Botao v-if="item.novaChave" variante="secundario" :bloco="false" :desabilitado="chat.enviando" @click="chat.enviarComoNova()">Enviar como nova mensagem</Botao>
          <RouterLink v-if="item.variante === 'sessao'" to="/login" class="link-botao">Entrar de novo</RouterLink>
        </div>
      </template>

      <div v-if="digitando" class="digitando" role="status" aria-label="Equilibrium está digitando"><i /><i /><i /></div>
    </div>

    <template #rodape>
      <form class="composer" @submit.prevent="enviar">
        <div class="campo-envio">
          <label class="sr-only" for="msg">Escreva sua mensagem</label>
          <textarea id="msg" v-model="chat.rascunho" class="campo" rows="1" placeholder="Escreva aqui..." :aria-describedby="mostrarContador ? 'contador' : undefined" @keydown="aoTeclar" />
          <button type="submit" class="enviar" :disabled="!podeEnviar" aria-label="Enviar mensagem">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
          </button>
        </div>
        <p v-if="mostrarContador" id="contador" class="texto-peq" :class="restante < 0 ? 'estouro' : 'texto-suave'" role="status">
          {{ restante >= 0 ? `${restante} caracteres restantes` : `${-restante} caracteres a mais que o permitido` }}
        </p>
        <button v-if="temMensagens && !chat.enviando" type="button" class="link-botao encerrar" @click="router.push('/checkin/fechamento')">Encerrar check-in</button>
      </form>
    </template>

    <FolhaInferior v-if="novaAberta" titulo="Começar uma nova conversa?" @fechar="novaAberta = false">
      <p class="texto-suave">A conversa atual será apagada. Seus Momentos e Memórias continuam guardados.</p>
      <Botao data-foco-inicial variante="secundario" @click="novaAberta = false">Continuar a atual</Botao>
      <Botao variante="perigo" :carregando="trocando" @click="substituir">Começar nova conversa</Botao>
    </FolhaInferior>
  </LayoutApp>
</template>

<style scoped>
.chip-btn { background: var(--cor-superficie-2); border: 1px solid var(--cor-linha); border-radius: 999px; padding: 6px 12px; min-height: 36px; font-size: var(--fs-peq); font-weight: 700; }
.meio { flex: 1; display: flex; flex-direction: column; justify-content: center; gap: 12px; }
.lista { flex: 1; min-height: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 12px; padding: 4px 0 12px; }
.composer { padding: 8px 16px 8px; display: flex; flex-direction: column; gap: 4px; }
.campo-envio { display: flex; gap: 8px; align-items: flex-end; }
.campo-envio .campo { border-radius: 24px; min-height: 48px; height: 48px; max-height: 120px; resize: none; padding-top: 11px; field-sizing: content; }
.enviar { flex: none; width: 48px; height: 48px; border-radius: 50%; border: 0; background: var(--cor-primaria); color: #fff; display: grid; place-items: center; }
.enviar:disabled { opacity: 0.45; cursor: not-allowed; }
.estouro { color: var(--cor-terracota); font-weight: 700; }
.encerrar { align-self: center; padding: 2px; min-height: 36px; }
.cta-apoio { display: inline-flex; align-items: center; justify-content: center; min-height: 48px; border-radius: 999px; background: var(--cor-terracota); color: #fff; font-weight: 800; text-decoration: none; padding: 10px 20px; }
.erro-chat { margin-left: 36px; border: 1px solid var(--cor-linha); }
.erro-chat.reconciliando { background: var(--cor-aviso-fundo); }
.digitando { display: flex; gap: 5px; margin-left: 36px; padding: 10px 14px; background: var(--cor-superficie); border-radius: 18px; width: fit-content; }
.digitando i { width: 7px; height: 7px; border-radius: 50%; background: var(--cor-texto-suave); animation: digitando 1.1s infinite; }
.digitando i:nth-child(2) { animation-delay: 0.15s; }
.digitando i:nth-child(3) { animation-delay: 0.3s; }
</style>
