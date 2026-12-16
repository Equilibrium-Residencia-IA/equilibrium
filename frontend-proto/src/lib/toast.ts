import { reactive } from 'vue'

export interface Toast { id: number; texto: string; acao?: { rotulo: string; fazer: () => void } }
export const toasts = reactive<Toast[]>([])
let n = 0

export function avisar(texto: string, acao?: Toast['acao'], ms = 6000): void {
  const t: Toast = { id: ++n, texto, acao }
  toasts.push(t)
  setTimeout(() => fechar(t.id), ms)
}
export function fechar(id: number): void {
  const i = toasts.findIndex((t) => t.id === id)
  if (i >= 0) toasts.splice(i, 1)
}
