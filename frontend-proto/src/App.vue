<script setup lang="ts">
import { onMounted } from 'vue'
import { RouterView } from 'vue-router'
import * as api from '@/api/endpoints'
import FrameCelular from '@/components/FrameCelular.vue'
import Toasts from '@/components/Toasts.vue'
import PainelDev from '@/dev/PainelDev.vue'
import { registro } from '@/dev/registro'
import { queryClient } from '@/lib/query'

// Descobre se a API está em modo local (cabeçalhos de depuração) com uma chamada pública.
onMounted(() => { void queryClient.fetchQuery({ queryKey: ['limites'], queryFn: api.limites }).catch(() => { registro.modoLocal ??= false }) })
</script>

<template>
  <FrameCelular>
    <div class="tela"><RouterView /></div>
    <Toasts />
  </FrameCelular>
  <PainelDev />
</template>

<style scoped>
.tela { flex: 1; min-height: 0; display: flex; flex-direction: column; }
</style>
