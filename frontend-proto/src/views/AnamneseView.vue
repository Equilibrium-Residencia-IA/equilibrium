<script setup lang="ts">
// Anamnese: renderiza SÓ a partir do esquema de GET /v1/perfil/onboarding (nenhum texto de pergunta fixo aqui).
// "Prefiro não responder" = OMITIR o campo (preserva o valor anterior); nunca grava esse texto. Nunca cria Momento.
import { useQuery } from '@tanstack/vue-query'
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import * as api from '@/api/endpoints'
import { ApiError, ehRedeError } from '@/api/erros'
import type { CampoOnboarding, RespostaCampo } from '@/api/tipos'
import Balao from '@/components/Balao.vue'
import Botao from '@/components/Botao.vue'
import FolhaInferior from '@/components/FolhaInferior.vue'
import Mascote from '@/components/Mascote.vue'
import { queryClient } from '@/lib/query'
import { avisar } from '@/lib/toast'
import { useSessao } from '@/stores/sessao'

interface ItemLista { nome_ou_apelido: string; relacao: string; rev: number | null }
interface Local { valor: unknown; livre: string; mostraLivre: boolean; omitido: boolean }
type Salvo = { valor?: unknown; texto_livre?: string | null; revisao?: number; itens?: { valor?: { nome_ou_apelido?: string; relacao?: string }; revisao?: number }[] }

const router = useRouter()
const sessao = useSessao()
const onb = useQuery({ queryKey: ['onboarding'], queryFn: api.onboarding, staleTime: 0 })
const campos = computed<CampoOnboarding[]>(() => [...(onb.data.value?.campos ?? [])].sort((a, b) => a.ordem - b.ordem))
const salvos = computed(() => (onb.data.value?.respostas ?? {}) as Record<string, Salvo>)

const passo = ref(0)
const local = reactive<Record<string, Local>>({})
const salvando = ref(false)
const erroGeral = ref('')
const errosCampo = reactive<Record<string, string>>({})
const conflito = ref(false)

const campo = computed(() => campos.value[passo.value])
const total = computed(() => campos.value.length)
const regras = computed(() => (campo.value?.regras ?? {}) as Record<string, any>)
const l = computed(() => (campo.value ? local[campo.value.campo_id] : undefined))
const ultimo = computed(() => passo.value === total.value - 1)
const rotulo = (id: string) => regras.value.rotulos?.[id] ?? id

const norm = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')

function inicial(c: CampoOnboarding): Local {
  const s = salvos.value[c.campo_id]
  let valor: unknown = c.tipo === 'multipla' ? [] : c.tipo === 'lista' ? [] : c.tipo === 'texto' ? '' : null
  if (c.tipo === 'lista') {
    valor = (s?.itens ?? []).map((i): ItemLista => ({ nome_ou_apelido: i.valor?.nome_ou_apelido ?? '', relacao: i.valor?.relacao ?? '', rev: i.revisao ?? null }))
  } else if (s?.valor !== undefined && s.valor !== null) {
    valor = Array.isArray(s.valor) ? [...s.valor] : s.valor
  }
  return { valor, livre: s?.texto_livre ?? '', mostraLivre: !!s?.texto_livre, omitido: false }
}

// Pré-preenche com o que já foi salvo (retomar de onde parou) sempre que o esquema/respostas chegam.
watch(() => onb.data.value, () => {
  for (const c of campos.value) local[c.campo_id] = inicial(c)
  const primeiroVazio = campos.value.findIndex((c) => !salvos.value[c.campo_id])
  passo.value = primeiroVazio < 0 ? 0 : primeiroVazio
}, { immediate: true })

const respondidos = computed(() => campos.value.filter((c) => salvos.value[c.campo_id]).length)

function escolher(id: string) {
  if (!l.value) return
  l.value.omitido = false
  if (campo.value.tipo === 'multipla') {
    const v = l.value.valor as string[]
    l.value.valor = v.includes(id) ? v.filter((x) => x !== id) : [...v, id]
  } else l.value.valor = id
}
function naoResponder() {
  if (!l.value) return
  l.value.omitido = true
  l.value.valor = campo.value.tipo === 'multipla' || campo.value.tipo === 'lista' ? [] : campo.value.tipo === 'texto' ? '' : null
}
const marcada = (id: string) => (campo.value.tipo === 'multipla' ? (l.value?.valor as string[]).includes(id) : l.value?.valor === id)
const itens = computed(() => (l.value?.valor ?? []) as ItemLista[])
function addItem() { if (itens.value.length < (regras.value.max_itens ?? 5)) { l.value!.omitido = false; (l.value!.valor as ItemLista[]).push({ nome_ou_apelido: '', relacao: '', rev: null }) } }
function tirarItem(i: number) { (l.value!.valor as ItemLista[]).splice(i, 1) }

function vazio(v: unknown) { return v === null || v === '' || (Array.isArray(v) && v.length === 0) }

/** Só envia o que mudou e o que não foi omitido; omissão preserva o valor salvo. */
function montar(): Record<string, RespostaCampo> {
  const out: Record<string, RespostaCampo> = {}
  for (const c of campos.value) {
    const x = local[c.campo_id]
    const s = salvos.value[c.campo_id]
    if (!x || x.omitido) continue
    const livre = x.livre.trim() || null
    if (c.tipo === 'lista') {
      const salvosPorNome = new Map((s?.itens ?? []).map((i) => [norm(i.valor?.nome_ou_apelido ?? ''), i]))
      const novos = (x.valor as ItemLista[]).filter((i) => i.nome_ou_apelido.trim()).map((i) => {
        const antigo = salvosPorNome.get(norm(i.nome_ou_apelido))
        return { nome_ou_apelido: i.nome_ou_apelido.trim(), ...(i.relacao.trim() ? { relacao: i.relacao.trim() } : {}), revisao_esperada: antigo?.revisao ?? null,
          mudou: !antigo || (antigo.valor?.relacao ?? '') !== i.relacao.trim() }
      }).filter((i) => i.mudou).map(({ mudou: _m, ...i }) => i)
      if (novos.length) out[c.campo_id] = { valor: novos, texto_livre: null, revisao_esperada: null }
      continue
    }
    if (vazio(x.valor) && !livre) continue
    if (JSON.stringify(x.valor) === JSON.stringify(s?.valor ?? (c.tipo === 'multipla' ? [] : null)) && livre === (s?.texto_livre ?? null)) continue
    out[c.campo_id] = { valor: vazio(x.valor) ? null : x.valor, texto_livre: livre, revisao_esperada: s?.revisao ?? null }
  }
  return out
}

async function salvar(sair: boolean) {
  salvando.value = true
  erroGeral.value = ''
  for (const k of Object.keys(errosCampo)) delete errosCampo[k]
  try {
    const lote = montar()
    if (Object.keys(lote).length) await api.salvarOnboarding(onb.data.value?.versao_formulario ?? 'anamnese-v1', lote)
    await queryClient.invalidateQueries({ queryKey: ['onboarding'] })
    await sessao.carregar().catch(() => {})
    avisar(sair ? 'Salvei o que você respondeu. Dá para continuar depois.' : 'Pronto, obrigada! Suas respostas foram salvas.')
    await router.replace('/inicio')
  } catch (e) {
    if (e instanceof ApiError && e.status === 409) conflito.value = true
    else if (e instanceof ApiError && e.codigo === 'respostas_invalidas') {
      const mapa = (e.corpo.campos ?? {}) as Record<string, string>
      let primeiro = -1
      campos.value.forEach((c, i) => {
        const m = mapa[c.chave_semantica] ?? mapa[c.campo_id]
        if (m) { errosCampo[c.campo_id] = m; if (primeiro < 0) primeiro = i }
      })
      if (primeiro >= 0) passo.value = primeiro
      erroGeral.value = e.message
    } else erroGeral.value = ehRedeError(e) ? 'Sem internet agora. Suas respostas continuam aqui; tente de novo.' : e instanceof ApiError ? e.message : 'Não consegui salvar agora.'
  } finally {
    salvando.value = false
  }
}

/** 409: a pessoa decide. Nada é sobrescrito em silêncio. */
async function manterSalvo() { conflito.value = false; await queryClient.invalidateQueries({ queryKey: ['onboarding'] }); await onb.refetch() }
async function usarMeu() {
  conflito.value = false
  const meu = JSON.parse(JSON.stringify(local)) as Record<string, Local>
  await onb.refetch() // traz as revisões atuais
  for (const k of Object.keys(meu)) local[k] = meu[k]
  await salvar(false)
}

function avancar() { if (ultimo.value) void salvar(false); else passo.value++ }
function voltar() { if (passo.value > 0) passo.value--; else void router.push('/inicio') }
function pular() { naoResponder(); avancar() }
</script>

<template>
  <div class="pagina">
    <header class="topo">
      <button type="button" class="voltar" aria-label="Voltar" @click="voltar">
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 5l-7 7 7 7" /></svg>
      </button>
      <div class="barra" role="progressbar" :aria-valuenow="passo + 1" aria-valuemin="1" :aria-valuemax="total || 1" :aria-label="`Pergunta ${passo + 1} de ${total}`">
        <i :style="{ width: total ? `${((passo + 1) / total) * 100}%` : '0%' }" />
      </div>
    </header>

    <div v-if="onb.isLoading.value" class="meio"><p class="texto-suave" role="status">Carregando as perguntas…</p></div>
    <div v-else-if="onb.isError.value" class="meio pilha">
      <p class="aviso-caixa erro" role="alert">Não consegui carregar as perguntas.</p>
      <Botao @click="onb.refetch()">Tentar de novo</Botao>
    </div>

    <div v-else-if="campo && l" class="corpo pilha">
      <p class="texto-peq texto-suave" aria-hidden="true">Pergunta {{ passo + 1 }} de {{ total }} <template v-if="respondidos">· {{ respondidos }} já respondida(s)</template></p>
      <div class="fala"><Mascote :tamanho="64" /><Balao>{{ campo.pergunta }}</Balao></div>

      <fieldset class="pilha fs">
        <legend class="sr-only">{{ campo.pergunta }}</legend>

        <template v-if="campo.tipo === 'opcao' || campo.tipo === 'multipla'">
          <p v-if="campo.tipo === 'multipla'" class="texto-peq texto-suave">Pode marcar mais de uma.</p>
          <label v-for="o in (regras.opcoes as string[])" :key="o" class="opcao" :class="{ marcada: marcada(o), quadrada: campo.tipo === 'multipla' }">
            <span>{{ rotulo(o) }}</span>
            <input :type="campo.tipo === 'multipla' ? 'checkbox' : 'radio'" :name="campo.campo_id" :checked="marcada(o)" @change="escolher(o)" />
            <span class="marca" aria-hidden="true"><svg v-if="marcada(o)" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5 9-10" /></svg></span>
          </label>
          <label class="opcao" :class="{ marcada: l.omitido }">
            <span>Prefiro não responder</span>
            <input type="radio" :name="campo.campo_id" :checked="l.omitido" @change="naoResponder" />
            <span class="marca" aria-hidden="true"><svg v-if="l.omitido" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5 9-10" /></svg></span>
          </label>
        </template>

        <template v-else-if="campo.tipo === 'texto'">
          <label class="rotulo-campo sr-only" :for="`c-${campo.campo_id}`">{{ campo.pergunta }}</label>
          <input v-if="regras.uma_linha" :id="`c-${campo.campo_id}`" v-model="(l.valor as string)" class="campo" :maxlength="regras.max_caracteres" autocomplete="off" :aria-invalid="!!errosCampo[campo.campo_id]" @input="l.omitido = false" />
          <textarea v-else :id="`c-${campo.campo_id}`" v-model="(l.valor as string)" class="campo" rows="4" :maxlength="regras.max_caracteres" :aria-invalid="!!errosCampo[campo.campo_id]" @input="l.omitido = false" />
          <p class="texto-peq texto-suave">{{ ((l.valor as string) ?? '').length }} / {{ regras.max_caracteres }}</p>
          <button type="button" class="link-botao" @click="naoResponder">Prefiro não responder</button>
        </template>

        <template v-else-if="campo.tipo === 'lista'">
          <p class="texto-peq texto-suave">Até {{ regras.max_itens }} pessoas. Só o nome ou apelido é obrigatório.</p>
          <div v-for="(it, i) in itens" :key="i" class="cartao suave pilha">
            <label class="rotulo-campo" :for="`n${i}`">Nome ou apelido</label>
            <input :id="`n${i}`" v-model="it.nome_ou_apelido" class="campo" :maxlength="regras.item_max_caracteres" autocomplete="off" />
            <label class="rotulo-campo" :for="`r${i}`">Relação (opcional)</label>
            <input :id="`r${i}`" v-model="it.relacao" class="campo" :maxlength="regras.item_max_caracteres" autocomplete="off" />
            <button type="button" class="link-botao perigo" @click="tirarItem(i)">Tirar da lista</button>
            <p v-if="it.rev" class="texto-peq texto-suave">Já guardado.</p>
          </div>
          <Botao v-if="itens.length < (regras.max_itens ?? 5)" variante="secundario" @click="addItem">Adicionar pessoa</Botao>
          <button type="button" class="link-botao" @click="naoResponder">Prefiro não responder</button>
        </template>

        <template v-else>
          <label v-for="op in [true, false]" :key="String(op)" class="opcao" :class="{ marcada: l.valor === op }">
            <span>{{ op ? 'Sim' : 'Não' }}</span>
            <input type="radio" :name="campo.campo_id" :checked="l.valor === op" @change="l.valor = op; l.omitido = false" />
            <span class="marca" aria-hidden="true" />
          </label>
          <button type="button" class="link-botao" @click="naoResponder">Prefiro não responder</button>
        </template>

        <template v-if="regras.texto_livre && campo.tipo !== 'texto' && campo.tipo !== 'lista'">
          <button v-if="!l.mostraLivre" type="button" class="link-botao" @click="l.mostraLivre = true">Escrever com minhas palavras</button>
          <div v-else>
            <label class="rotulo-campo" :for="`l-${campo.campo_id}`">Com minhas palavras</label>
            <textarea :id="`l-${campo.campo_id}`" v-model="l.livre" class="campo" rows="3" :maxlength="regras.texto_livre.max_caracteres" />
            <p class="texto-peq texto-suave">{{ l.livre.length }} / {{ regras.texto_livre.max_caracteres }}</p>
          </div>
        </template>
      </fieldset>

      <p v-if="errosCampo[campo.campo_id]" class="aviso-caixa erro" role="alert">{{ errosCampo[campo.campo_id] }}</p>
      <p v-else-if="erroGeral" class="aviso-caixa erro" role="alert">{{ erroGeral }}</p>

      <div class="pilha fim">
        <Botao :carregando="salvando" @click="avancar">{{ ultimo ? 'Concluir' : 'Continuar' }}</Botao>
        <div class="linha-acoes sec">
          <button v-if="!ultimo" type="button" class="link-botao" @click="pular">Pular esta pergunta</button>
          <button type="button" class="link-botao" :disabled="salvando" @click="salvar(true)">Salvar e continuar depois</button>
        </div>
      </div>
    </div>

    <FolhaInferior v-if="conflito" titulo="Isto mudou em outro lugar" @fechar="conflito = false">
      <p class="texto-suave">Suas respostas salvas foram alteradas depois que você abriu esta tela. Nada foi sobrescrito. O que você prefere?</p>
      <Botao data-foco-inicial variante="secundario" @click="manterSalvo">Manter o que está salvo</Botao>
      <Botao @click="usarMeu">Usar o que escrevi agora</Botao>
    </FolhaInferior>
  </div>
</template>

<style scoped>
.pagina { flex: 1; min-height: 0; display: flex; flex-direction: column; }
.topo { display: flex; align-items: center; gap: 8px; padding: 14px 12px 6px; }
.voltar { width: var(--alvo-min); height: var(--alvo-min); display: grid; place-items: center; background: none; border: 0; border-radius: 50%; color: var(--cor-primaria); }
.barra { flex: 1; height: 8px; background: var(--cor-linha); border-radius: 99px; overflow: hidden; margin-right: 12px; }
.barra i { display: block; height: 100%; background: var(--cor-primaria); border-radius: 99px; transition: width 0.25s; }
.corpo { flex: 1; overflow-y: auto; padding: 8px 20px 24px; }
.meio { flex: 1; display: flex; flex-direction: column; justify-content: center; padding: 20px; }
.fala { display: flex; align-items: center; gap: 10px; }
.fala :deep(.balao) { flex: 1; font-size: 1rem; text-align: left; }
.fala :deep(.balao::after) { left: -10px; bottom: auto; top: 50%; transform: translateY(-50%) rotate(135deg); }
.fs { border: 0; padding: 0; margin: 0; }
.fim { margin-top: 8px; }
.sec { justify-content: space-between; }
</style>
