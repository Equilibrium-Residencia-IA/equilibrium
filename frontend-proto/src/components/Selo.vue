<script setup lang="ts">
// Selo visível para tudo que NÃO vem de um contrato da API (mock, a decidir).
defineProps<{ tipo?: 'mock' | 'decidir' }>()
</script>
<template>
  <span class="selo" :class="tipo ?? 'mock'" :title="(tipo ?? 'mock') === 'mock' ? 'Sem contrato na API: simulado no protótipo' : 'Decisão de produto pendente'">
    {{ (tipo ?? 'mock') === 'mock' ? 'mock' : 'a decidir' }}
  </span>
</template>
<style scoped>
.selo { display: inline-block; padding: 1px 8px; border-radius: 6px; font-size: 0.6875rem; font-weight: 800; letter-spacing: 0.05em; text-transform: uppercase; vertical-align: middle; }
.mock { background: #fde68a; color: #5b4300; border: 1px dashed #b08900; }
.decidir { background: #e9d5ff; color: #4a1d7a; border: 1px dashed #7e3fb8; }
</style>
