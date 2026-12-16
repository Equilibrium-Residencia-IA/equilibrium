<script setup lang="ts">
// Balão de fala do mascote (cartão branco com cauda para baixo).
</script>
<template>
  <div class="balao" role="status"><slot /></div>
</template>
<style scoped>
.balao { position: relative; background: #fff; border: 2px solid var(--cor-primaria); border-radius: 22px; padding: 14px 18px; text-align: center; font-size: 1.125rem; font-weight: 700; line-height: 1.3; box-shadow: var(--sombra-card); }
.balao::after { content: ''; position: absolute; left: 50%; bottom: -11px; width: 18px; height: 18px; background: #fff; border-right: 2px solid var(--cor-primaria); border-bottom: 2px solid var(--cor-primaria); transform: translateX(-50%) rotate(45deg); }
</style>
