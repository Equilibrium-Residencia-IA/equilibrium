<script setup lang="ts">
// Cartão de gravação CONFIRMADA: nasce da lista `efeitos` da resposta, nunca do texto do modelo.
import { computed } from 'vue'
import type { ItemChat } from '@/stores/chat'
import { dataBR, diaMes } from '@/lib/relogio'
import Botao from './Botao.vue'

const props = defineProps<{ item: Extract<ItemChat, { tipo: 'efeito' }>; expirou: boolean }>()
defineEmits<{ (e: 'desfazer'): void }>()

const e = computed(() => props.item.efeito)
const ehMomento = computed(() => e.value.tipo.startsWith('momento'))
const titulo = computed(() => ({
  momento_criado: 'Momento salvo', momento_atualizado: 'Momento atualizado',
  memoria_perfil_criada: 'Guardei no seu Perfil', memoria_perfil_atualizada: 'Atualizei no seu Perfil',
}[e.value.tipo]))
const classif = computed(() => ({ classificada: 'classificação automática', sem_rotulo: 'sem classificação emocional', indisponivel: 'classificação indisponível agora' }[e.value.classificacao ?? 'classificada']))
const podeDesfazer = computed(() => e.value.desfazivel && !!e.value.acao_id)
</script>

<template>
  <article class="cartao-efeito anima-entrada" :aria-label="titulo">
    <div class="linha">
      <span class="ok" aria-hidden="true">✓</span>
      <strong>{{ titulo }}</strong>
    </div>
    <p class="resumo">{{ e.resumo }}</p>
    <p v-if="ehMomento" class="texto-peq texto-suave">
      <template v-if="e.data_do_acontecimento">Aconteceu em {{ diaMes(e.data_do_acontecimento) }}</template><template v-else>Sem data do acontecimento</template>
      · registrado em {{ diaMes(e.data_do_registro) }}<span class="sr-only"> ({{ dataBR(e.data_do_registro) }})</span>
      <template v-if="e.classificacao"> · {{ classif }}</template>
    </p>
    <p v-if="item.estado === 'desfeito'" class="desfeito" role="status">Desfeito.</p>
    <p v-else-if="item.estado === 'conflito'" class="aviso-caixa" role="alert">Isto mudou em outro lugar, então não desfiz.</p>
    <div v-else class="linha-acoes">
      <Botao
        v-if="podeDesfazer" variante="secundario" :bloco="false" class="mini-botao" :carregando="item.estado === 'desfazendo'"
        :desabilitado="expirou" :title="expirou ? 'A janela para desfazer já passou' : undefined" @click="$emit('desfazer')"
      >Desfazer</Botao>
    </div>
    <p v-if="expirou && podeDesfazer && item.estado === 'ativo'" class="texto-peq texto-suave">A janela para desfazer já passou.</p>
  </article>
</template>

<style scoped>
.cartao-efeito { background: #e3ebe2; border: 1px solid #c4d3c3; border-radius: var(--raio-card); padding: 12px 14px; display: flex; flex-direction: column; gap: 4px; margin-left: 36px; }
.ok { width: 20px; height: 20px; display: grid; place-items: center; background: var(--cor-ok); color: #fff; border-radius: 50%; font-size: 0.75rem; }
.resumo { font-weight: 600; }
.desfeito { font-weight: 700; color: var(--cor-texto-suave); }
.mini-botao { min-height: var(--alvo-min); padding: 6px 18px; }
</style>
