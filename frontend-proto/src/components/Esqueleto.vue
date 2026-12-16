<script setup lang="ts">
withDefaults(defineProps<{ linhas?: number; altura?: number }>(), { linhas: 3, altura: 64 })
</script>
<template>
  <div class="pilha" role="status" aria-live="polite" aria-label="Carregando">
    <div v-for="i in linhas" :key="i" class="esq" :style="{ height: altura + 'px' }" />
  </div>
</template>
<style scoped>
.esq { border-radius: var(--raio-card); background: linear-gradient(90deg, #ece3d6 25%, #f5eee4 50%, #ece3d6 75%); background-size: 200% 100%; animation: brilho 1.4s linear infinite; }
@keyframes brilho { to { background-position: -200% 0; } }
</style>
