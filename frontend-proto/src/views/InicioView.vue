<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import * as api from '@/api/endpoints'
import Balao from '@/components/Balao.vue'
import Botao from '@/components/Botao.vue'
import LayoutApp from '@/components/LayoutApp.vue'
import Mascote from '@/components/Mascote.vue'
import * as cliente from '@/lib/cliente'
import { useSessao } from '@/stores/sessao'

const sessao = useSessao()
const router = useRouter()
const chat = useQuery({ queryKey: ['chat-ativo'], queryFn: api.chatAtivo })
const temChat = computed(() => !!chat.data.value?.conversa)
const primeiro = computed(() => sessao.primeiroAcesso)

const saudacao = computed(() => {
  const n = sessao.nome
  return primeiro.value ? `Oi${n ? ', ' + n : ''}! Que bom ter você aqui.` : `Boas-vindas de volta${n ? ', ' + n : ''}!`
})

const comecar = () => router.push(sessao.termosAceitos ? '/onboarding' : { path: '/termos', query: { voltar: '/onboarding' } })
function pular() {
  if (sessao.conta) cliente.pularOnboarding(sessao.conta)
  sessao.primeiroAcesso = false
}
</script>

<template>
  <LayoutApp :nav="!primeiro">
    <div class="topo">
      <RouterLink v-if="!primeiro" to="/ajustes" class="engrenagem" aria-label="Ajustes e privacidade">
        <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" /></svg>
      </RouterLink>
    </div>

    <div class="miolo">
      <Balao>{{ saudacao }}</Balao>
      <Mascote :tamanho="170" acenando />

      <template v-if="primeiro">
        <p class="centro texto-suave">Vamos começar com algumas perguntas rápidas para eu te conhecer melhor.</p>
        <Botao @click="comecar">Começar agora</Botao>
        <p class="centro texto-peq texto-suave">Uma pergunta por vez, no seu ritmo.</p>
        <button v-if="sessao.termosAceitos" type="button" class="link-botao" @click="pular">Pular por enquanto</button>
      </template>

      <template v-else>
        <div class="pilha botoes">
          <p v-if="chat.isError.value" class="aviso-caixa" role="alert">Não consegui ver se há uma conversa em andamento. <button type="button" class="link-botao" @click="chat.refetch()">Tentar de novo</button></p>
          <Botao @click="router.push('/checkin')">{{ temChat ? 'Continuar check-in' : 'Fazer meu check-in' }}</Botao>
          <Botao variante="secundario" @click="router.push('/relatorio')">Ver meu relatório</Botao>
        </div>
      </template>
    </div>
  </LayoutApp>
</template>

<style scoped>
.topo { display: flex; justify-content: flex-end; min-height: 52px; padding-top: 8px; }
.engrenagem { width: var(--alvo-min); height: var(--alvo-min); display: grid; place-items: center; border-radius: 50%; color: var(--cor-primaria); }
.miolo { flex: 1; display: flex; flex-direction: column; align-items: stretch; justify-content: center; gap: 18px; }
.miolo > svg { align-self: center; }
.botoes { margin-top: 6px; }
.dois > * { flex: 1; }
</style>
