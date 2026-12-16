<script setup lang="ts">
import Mascote from './Mascote.vue'
defineProps<{ titulo: string; texto?: string }>()
</script>
<template>
  <div class="vazio cartao suave centro">
    <Mascote :tamanho="72" />
    <h2>{{ titulo }}</h2>
    <p v-if="texto" class="texto-suave">{{ texto }}</p>
    <slot />
  </div>
</template>
<style scoped>
.vazio { display: flex; flex-direction: column; align-items: center; gap: var(--esp-2); padding: var(--esp-5) var(--esp-4); }
</style>
