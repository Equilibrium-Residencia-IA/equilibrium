<script setup lang="ts">
withDefaults(defineProps<{
  variante?: 'primario' | 'secundario' | 'perigo' | 'perigo-contorno'
  carregando?: boolean
  desabilitado?: boolean
  bloco?: boolean
  tipo?: 'button' | 'submit'
}>(), { variante: 'primario', tipo: 'button', bloco: true })
defineEmits<{ (e: 'click', ev: MouseEvent): void }>()
</script>

<template>
  <button
    :type="tipo" class="botao" :class="[variante, { bloco }]" :disabled="desabilitado || carregando"
    :aria-busy="carregando || undefined" @click="$emit('click', $event)"
  >
    <span v-if="carregando" class="giro" aria-hidden="true" />
    <slot />
  </button>
</template>

<style scoped>
.botao {
  display: inline-flex; align-items: center; justify-content: center; gap: 10px; min-height: 52px; padding: 12px 22px; border-radius: var(--raio-pilula);
  border: 2px solid transparent; font-weight: 800; font-size: var(--fs-corpo); text-align: center; line-height: 1.2; transition: background 0.15s;
}
.bloco { width: 100%; }
.primario { background: var(--cor-primaria); color: var(--cor-sobre-primaria); }
.primario:hover:not(:disabled) { background: var(--cor-primaria-hover); }
.secundario { background: transparent; color: var(--cor-primaria); border-color: var(--cor-primaria); }
.secundario:hover:not(:disabled) { background: rgb(30 58 52 / 7%); }
.perigo { background: var(--cor-terracota); color: #fff; }
.perigo:hover:not(:disabled) { background: var(--cor-terracota-hover); }
.perigo-contorno { background: transparent; color: var(--cor-terracota); border-color: var(--cor-terracota); }
.botao:disabled { opacity: 0.55; cursor: not-allowed; }
.giro { width: 16px; height: 16px; border-radius: 50%; border: 2.5px solid currentcolor; border-right-color: transparent; animation: gira 0.8s linear infinite; }
@keyframes gira { to { transform: rotate(360deg); } }
</style>
