<script setup lang="ts">
import AjudaLink from './AjudaLink.vue'
import BarraNav from './BarraNav.vue'
// Estrutura das telas autenticadas: conteúdo rolável + (opcional) ajuda fixa + navegação inferior.
withDefaults(defineProps<{ ajuda?: boolean; nav?: boolean; rolagem?: boolean }>(), { ajuda: true, nav: true, rolagem: true })
</script>
<template>
  <div class="layout">
    <main class="corpo" :class="{ rolagem }" tabindex="-1"><slot /></main>
    <slot name="rodape" />
    <div v-if="ajuda" class="ajuda-fixa"><AjudaLink /></div>
    <BarraNav v-if="nav" />
  </div>
</template>
<style scoped>
.layout { display: flex; flex-direction: column; height: 100%; min-height: 0; }
.corpo { flex: 1; min-height: 0; display: flex; flex-direction: column; padding: 0 20px 12px; }
.corpo.rolagem { overflow-y: auto; }
.ajuda-fixa { display: flex; justify-content: center; padding: 6px 20px 10px; }
</style>
