<script setup lang="ts">
// "Preciso de ajuda agora": sempre no mesmo lugar, com peso visual e contraste AA.
</script>
<template>
  <RouterLink to="/apoio" class="ajuda">
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 21s-7-6.2-7-11a7 7 0 0 1 14 0c0 4.8-7 11-7 11z" /><circle cx="12" cy="10" r="2.5" /></svg>
    Preciso de ajuda agora
  </RouterLink>
</template>
<style scoped>
.ajuda {
  display: inline-flex; align-items: center; justify-content: center; gap: 8px; min-height: var(--alvo-min); padding: 8px 16px; border-radius: var(--raio-pilula);
  background: var(--cor-terracota-suave); color: #7d2f22; font-weight: 800; font-size: var(--fs-peq); text-decoration: none; border: 1.5px solid #e3b3a7;
}
.ajuda:hover { background: #efc9be; }
</style>
