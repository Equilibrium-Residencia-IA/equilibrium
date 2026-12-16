<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { novaChave } from '@/api/http'
import { ApiError, ehRedeError } from '@/api/erros'
import Balao from '@/components/Balao.vue'
import Botao from '@/components/Botao.vue'
import FolhaInferior from '@/components/FolhaInferior.vue'
import LayoutApp from '@/components/LayoutApp.vue'
import Mascote from '@/components/Mascote.vue'
import Selo from '@/components/Selo.vue'
import { queryClient } from '@/lib/query'
import { avisar } from '@/lib/toast'
import { useChat } from '@/stores/chat'

const chat = useChat()
const router = useRouter()
const usaFechamento = import.meta.env.VITE_FEATURE_FECHAMENTO !== 'false'
const OPCOES = ['Falar com alguém de confiança', 'Dar uma caminhada curta', 'Beber um copo de água']
const confirmar = ref(false)
const concluindo = ref(false)
const erro = ref('')
// UMA chave por tentativa de concluir: reusada em retries (503/rede), nova só se a pessoa reabrir a confirmação.
let chave = ''

const semConversa = computed(() => !chat.temConversa && !chat.carregando)

onMounted(async () => { if (!chat.temConversa) await chat.carregar().catch(() => {}) })

function abrir() { chave = novaChave(); erro.value = ''; confirmar.value = true }

async function concluir() {
  concluindo.value = true
  erro.value = ''
  try {
    const r = await chat.concluir(chave)
    confirmar.value = false
    await queryClient.invalidateQueries({ queryKey: ['chat-ativo'] })
    avisar(`Check-in concluído. A conversa foi apagada (${r.mensagens_apagadas} mensagens). Seus Momentos e Memórias continuam.`)
    await router.replace('/inicio')
  } catch (e) {
    if (ehRedeError(e)) erro.value = 'Sem internet agora. Nada foi apagado. Tente de novo quando voltar.'
    else if (e instanceof ApiError && e.status === 409) erro.value = 'Ainda estou terminando a última resposta. Nada foi apagado. Tente de novo em instantes.'
    else if (e instanceof ApiError && e.status === 404) { confirmar.value = false; avisar('Essa conversa já tinha sido concluída.'); await queryClient.invalidateQueries({ queryKey: ['chat-ativo'] }); await router.replace('/inicio') }
    else if (e instanceof ApiError && e.status === 503) erro.value = 'Não consegui concluir agora. Nada foi apagado. Tente de novo.'
    else erro.value = e instanceof ApiError ? e.message : 'Não consegui concluir agora. Tente de novo.'
  } finally {
    concluindo.value = false
  }
}
</script>

<template>
  <LayoutApp :nav="false">
    <div class="miolo">
      <Balao>Obrigado por conversar comigo hoje!</Balao>
      <Mascote :tamanho="150" />

      <template v-if="usaFechamento">
        <fieldset class="pilha fs">
          <legend class="grande">Que tal uma pequena ação para hoje? <Selo /></legend>
          <p class="texto-peq texto-suave">Só neste aparelho; não vai para a API nem fica ligada à conversa.</p>
          <label v-for="o in OPCOES" :key="o" class="opcao" :class="{ marcada: chat.pequenaAcao === o }">
            <span>{{ o }}</span>
            <input v-model="chat.pequenaAcao" type="radio" name="acao" :value="o" />
            <span class="marca" aria-hidden="true"><svg v-if="chat.pequenaAcao === o" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5 9-10" /></svg></span>
          </label>
        </fieldset>
      </template>

      <p v-if="semConversa" class="aviso-caixa" role="status">Não há conversa em andamento para concluir.</p>
      <div class="pilha">
        <Botao :desabilitado="semConversa" @click="abrir">Concluir check-in</Botao>
        <button type="button" class="link-botao centro" @click="router.push('/checkin')">Agora não</button>
      </div>
    </div>

    <FolhaInferior v-if="confirmar" titulo="Concluir o check-in?" @fechar="!concluindo && (confirmar = false)">
      <p class="texto-suave">Ao concluir, a conversa será apagada. Seus Momentos e Memórias continuam guardados.</p>
      <p v-if="erro" class="aviso-caixa erro" role="alert">{{ erro }}</p>
      <Botao data-foco-inicial variante="secundario" :desabilitado="concluindo" @click="confirmar = false">Continuar conversando</Botao>
      <Botao variante="perigo" :carregando="concluindo" @click="concluir">{{ erro ? 'Tentar de novo' : 'Concluir e apagar a conversa' }}</Botao>
    </FolhaInferior>
  </LayoutApp>
</template>

<style scoped>
.miolo { flex: 1; display: flex; flex-direction: column; justify-content: center; gap: 18px; padding-top: 16px; }
.miolo > svg { align-self: center; }
.fs { border: 0; padding: 0; margin: 0; }
.grande { font-weight: 800; font-size: 1.0625rem; padding: 0 0 6px; }
</style>
