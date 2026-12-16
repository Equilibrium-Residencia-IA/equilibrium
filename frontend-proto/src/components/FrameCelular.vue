<script setup lang="ts">
// Frame de celular 390x844 centralizado em janela larga; em tela estreita ocupa a tela inteira.
</script>
<template>
  <div class="palco">
    <div class="frame">
      <div class="manchas" aria-hidden="true"><i class="m1" /><i class="m2" /></div>
      <div class="conteudo"><slot /></div>
      <div id="sobreposicao" />
    </div>
  </div>
</template>
<style scoped>
.palco { min-height: 100vh; display: grid; place-items: center; padding: 16px; }
.frame {
  position: relative; width: var(--frame-larg); height: min(var(--frame-alt), calc(100vh - 32px)); min-height: 560px; overflow: hidden;
  background: var(--cor-fundo); border-radius: 36px; box-shadow: 0 0 0 10px #1c1c1c, 0 24px 60px rgb(0 0 0 / 35%); isolation: isolate;
}
.conteudo { position: relative; z-index: 1; height: 100%; display: flex; flex-direction: column; overflow: hidden; }
.manchas i { position: absolute; border-radius: 50%; z-index: 0; }
.m1 { width: 220px; height: 220px; background: var(--cor-pessego); opacity: 0.45; top: -70px; right: -80px; }
.m2 { width: 200px; height: 200px; background: var(--cor-salvia); opacity: 0.55; bottom: 60px; left: -90px; }
#sobreposicao { position: absolute; inset: 0; z-index: 40; pointer-events: none; }
#sobreposicao > * { pointer-events: auto; }
@media (max-width: 480px) {
  .palco { padding: 0; display: block; }
  .frame { width: 100%; height: 100vh; height: 100dvh; border-radius: 0; box-shadow: none; }
}
</style>
