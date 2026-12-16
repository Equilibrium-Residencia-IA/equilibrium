// L-06 (BLOQUEANTE no backend): GET/PATCH /v1/momentos NÃO devolvem `revisao`, mas PATCH e DELETE exigem `revisao`.
// Alternativa honesta: o cliente conta só as revisões que ELE causou (Momento novo começa em 1). Se um 409 mostrar que o
// Momento mudou por outro caminho (ex.: o chat atualizou), a edição fica BLOQUEADA para esse Momento: nunca adivinhamos a
// revisão em tentativa e erro, porque isso burlaria a proteção contra sobrescrita (§3).
import { reactive } from 'vue'

const mapa = new Map<string, number>()
export const bloqueados = reactive(new Set<string>())

export const revisaoDe = (id: string): number => mapa.get(id) ?? 1
export const avancarRevisao = (id: string): void => { mapa.set(id, revisaoDe(id) + 1) }
export const bloquear = (id: string): void => { bloqueados.add(id) }
export const estaBloqueado = (id: string): boolean => bloqueados.has(id)
