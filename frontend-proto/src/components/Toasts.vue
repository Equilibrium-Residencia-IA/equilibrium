<script setup lang="ts">
import { fechar, toasts } from '@/lib/toast'
</script>
<template>
  <div class="pilha-toast" role="status" aria-live="polite">
    <div v-for="t in toasts" :key="t.id" class="toast anima-entrada">
      <span>{{ t.texto }}</span>
      <button v-if="t.acao" class="acao" type="button" @click="t.acao.fazer(); fechar(t.id)">{{ t.acao.rotulo }}</button>
      <button class="x" type="button" aria-label="Fechar aviso" @click="fechar(t.id)">×</button>
    </div>
  </div>
</template>
<style scoped>
.pilha-toast { position: absolute; left: 12px; right: 12px; bottom: 76px; z-index: 60; display: flex; flex-direction: column; gap: 8px; pointer-events: none; }
.toast { pointer-events: auto; display: flex; align-items: center; gap: 10px; background: var(--cor-primaria); color: var(--cor-sobre-primaria); padding: 10px 12px 10px 16px; border-radius: 16px; font-size: var(--fs-peq); box-shadow: var(--sombra-card); }
.toast span { flex: 1; }
.acao { background: none; border: 0; color: #ffd9cf; font-weight: 800; text-decoration: underline; min-height: 36px; padding: 0 6px; }
.x { background: none; border: 0; color: inherit; font-size: 1.25rem; min-width: 36px; min-height: 36px; }
</style>
