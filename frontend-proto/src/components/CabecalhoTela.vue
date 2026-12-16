<script setup lang="ts">
import { useRouter } from 'vue-router'
const props = defineProps<{ titulo: string; voltarPara?: string; semVoltar?: boolean }>()
const router = useRouter()
const voltar = () => (props.voltarPara ? router.push(props.voltarPara) : router.back())
</script>
<template>
  <header class="cab">
    <button v-if="!semVoltar" class="voltar" type="button" aria-label="Voltar" @click="voltar">
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 5l-7 7 7 7" /></svg>
    </button>
    <h1 class="t">{{ titulo }}</h1>
    <div class="dir"><slot /></div>
  </header>
</template>
<style scoped>
.cab { display: flex; align-items: center; gap: var(--esp-2); padding: 14px 12px 8px; min-height: 60px; }
.voltar { width: var(--alvo-min); height: var(--alvo-min); display: grid; place-items: center; background: none; border: 0; border-radius: 50%; color: var(--cor-primaria); }
.t { font-size: 1.0625rem; flex: 1; text-align: center; }
.dir { min-width: var(--alvo-min); display: flex; justify-content: flex-end; }
</style>
