<script setup lang="ts">
defineProps<{ papel: 'usuario' | 'assistente'; texto: string }>()
</script>
<template>
  <div class="linha-chat anima-entrada" :class="papel">
    <span v-if="papel === 'assistente'" class="avatar" aria-hidden="true">🐼</span>
    <div class="bolha" :class="papel">
      <span class="sr-only">{{ papel === 'usuario' ? 'Você: ' : 'Equilibrium: ' }}</span>{{ texto }}
    </div>
  </div>
</template>
<style scoped>
.linha-chat { display: flex; align-items: flex-end; gap: 8px; }
.linha-chat.usuario { justify-content: flex-end; }
.avatar { width: 28px; height: 28px; display: grid; place-items: center; background: #fff; border-radius: 50%; font-size: 1rem; flex: none; }
.bolha { max-width: 82%; padding: 10px 14px; border-radius: 18px; white-space: pre-wrap; overflow-wrap: anywhere; }
.bolha.assistente { background: var(--cor-superficie); border: 1px solid var(--cor-linha); border-bottom-left-radius: 6px; }
.bolha.usuario { background: var(--cor-primaria); color: var(--cor-sobre-primaria); border-bottom-right-radius: 6px; }
</style>
