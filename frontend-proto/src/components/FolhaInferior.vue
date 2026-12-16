<script setup lang="ts">
// Bottom sheet modal: escurece o fundo, Esc e toque fora fecham, foco preso e devolvido ao fechar.
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'

const props = defineProps<{ titulo: string; fecharAoTocarFora?: boolean }>()
const emit = defineEmits<{ (e: 'fechar'): void }>()
const caixa = ref<HTMLElement | null>(null)
const idTitulo = `folha-${Math.random().toString(36).slice(2, 8)}`
let anterior: HTMLElement | null = null

const focaveis = () =>
  Array.from(caixa.value?.querySelectorAll<HTMLElement>('button:not([disabled]), [href], input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])') ?? [])

function aoTeclar(e: KeyboardEvent) {
  if (e.key === 'Escape') { e.stopPropagation(); emit('fechar'); return }
  if (e.key !== 'Tab') return
  const f = focaveis()
  if (!f.length) return
  const primeiro = f[0], ultimo = f[f.length - 1]
  if (e.shiftKey && document.activeElement === primeiro) { e.preventDefault(); ultimo.focus() }
  else if (!e.shiftKey && document.activeElement === ultimo) { e.preventDefault(); primeiro.focus() }
}

onMounted(async () => {
  anterior = document.activeElement as HTMLElement | null
  document.addEventListener('keydown', aoTeclar)
  await nextTick()
  // Foco inicial na ação segura (marcada com data-foco-inicial); senão no primeiro botão.
  ;(caixa.value?.querySelector<HTMLElement>('[data-foco-inicial]') ?? focaveis()[0])?.focus()
})
onBeforeUnmount(() => {
  document.removeEventListener('keydown', aoTeclar)
  anterior?.focus?.()
})
</script>

<template>
  <Teleport to="#sobreposicao">
    <div class="fundo" @click.self="props.fecharAoTocarFora !== false && emit('fechar')">
      <div ref="caixa" class="folha anima-entrada" role="dialog" aria-modal="true" :aria-labelledby="idTitulo">
        <h2 :id="idTitulo" class="titulo">{{ titulo }}</h2>
        <slot />
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.fundo { position: absolute; inset: 0; background: rgb(20 30 27 / 55%); display: flex; align-items: flex-end; }
.folha {
  width: 100%; max-height: 88%; overflow: auto; background: var(--cor-superficie); border-radius: 26px 26px 0 0; padding: 24px 20px calc(24px + env(safe-area-inset-bottom));
  display: flex; flex-direction: column; gap: var(--esp-3);
}
.titulo { font-size: 1.25rem; }
</style>
