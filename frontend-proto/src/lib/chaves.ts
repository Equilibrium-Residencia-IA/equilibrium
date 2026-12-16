// Idempotency-Key por tentativa lógica: UMA chave por pedido de relatório (período + síntese), reusada em retries.
// sessionStorage: some ao fechar a aba. Só guarda uuids, nunca conteúdo.
import { novaChave } from '@/api/http'

const PREFIXO = 'eq.chave.relatorio.'

export function chaveRelatorio(inicio: string, fim: string, sintese: boolean, renovar = false): string {
  const id = `${PREFIXO}${inicio}.${fim}.${sintese ? 1 : 0}`
  const atual = sessionStorage.getItem(id)
  if (atual && !renovar) return atual
  const nova = novaChave()
  sessionStorage.setItem(id, nova)
  return nova
}
