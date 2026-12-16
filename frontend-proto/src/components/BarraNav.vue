<script setup lang="ts">
const itens = [
  { para: '/inicio', rotulo: 'Início', d: 'M4 11l8-7 8 7v9a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z' },
  { para: '/checkin', rotulo: 'Check-in', d: 'M4 5h16v11H9l-5 4z' },
  { para: '/relatorio', rotulo: 'Relatório', d: 'M5 20V10M12 20V4M19 20v-7' },
]
</script>
<template>
  <nav class="nav" aria-label="Principal">
    <RouterLink v-for="i in itens" :key="i.para" :to="i.para" class="item" active-class="ativo">
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path :d="i.d" /></svg>
      <span>{{ i.rotulo }}</span>
    </RouterLink>
  </nav>
</template>
<style scoped>
.nav { display: flex; background: var(--cor-superficie); border-top: 1px solid var(--cor-linha); padding-bottom: env(safe-area-inset-bottom); }
.item { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px; min-height: 56px; padding: 6px 2px; text-decoration: none; color: var(--cor-texto-suave); font-size: 0.6875rem; font-weight: 700; }
.item.ativo { color: var(--cor-primaria); }
.item.ativo svg { stroke-width: 2.6; }
</style>
