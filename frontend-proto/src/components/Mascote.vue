<script setup lang="ts">
// Panda da marca (SVG inline). Decorativo: aria-hidden. A animação respeita prefers-reduced-motion (base.css).
withDefaults(defineProps<{ tamanho?: number; acenando?: boolean }>(), { tamanho: 120, acenando: false })
</script>

<template>
  <svg :width="tamanho" :height="tamanho" viewBox="0 0 120 120" aria-hidden="true" focusable="false" class="mascote" :class="{ acenando }">
    <ellipse cx="60" cy="108" rx="34" ry="6" fill="#1e3a34" opacity=".08" />
    <circle cx="26" cy="28" r="15" fill="#1e2b27" />
    <circle cx="94" cy="28" r="15" fill="#1e2b27" />
    <ellipse cx="60" cy="62" rx="44" ry="40" fill="#fff" stroke="#1e2b27" stroke-width="2.5" />
    <ellipse cx="42" cy="58" rx="12" ry="15" fill="#1e2b27" transform="rotate(18 42 58)" />
    <ellipse cx="78" cy="58" rx="12" ry="15" fill="#1e2b27" transform="rotate(-18 78 58)" />
    <circle cx="43" cy="56" r="4.5" fill="#fff" />
    <circle cx="77" cy="56" r="4.5" fill="#fff" />
    <circle cx="44.5" cy="55" r="1.8" fill="#1e2b27" />
    <circle cx="75.5" cy="55" r="1.8" fill="#1e2b27" />
    <ellipse cx="60" cy="72" rx="6" ry="4.2" fill="#1e2b27" />
    <path d="M52 80 Q60 87 68 80" stroke="#1e2b27" stroke-width="2.4" fill="none" stroke-linecap="round" />
    <circle cx="30" cy="74" r="6" fill="#f2c9bf" opacity=".8" />
    <circle cx="90" cy="74" r="6" fill="#f2c9bf" opacity=".8" />
    <g class="braco"><ellipse cx="98" cy="96" rx="9" ry="13" fill="#1e2b27" transform="rotate(25 98 96)" /></g>
  </svg>
</template>

<style scoped>
.acenando .braco { transform-origin: 98px 108px; animation: acenar 1.6s ease-in-out 2; }
@keyframes acenar { 0%, 100% { transform: rotate(0); } 30% { transform: rotate(-28deg); } 60% { transform: rotate(8deg); } }
</style>
