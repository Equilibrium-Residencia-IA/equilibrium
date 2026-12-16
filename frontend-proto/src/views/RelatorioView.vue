<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import * as api from '@/api/endpoints'
import { ApiError } from '@/api/erros'
import Botao from '@/components/Botao.vue'
import CabecalhoTela from '@/components/CabecalhoTela.vue'
import LayoutApp from '@/components/LayoutApp.vue'
import Mascote from '@/components/Mascote.vue'
import { chaveRelatorio } from '@/lib/chaves'
import * as cliente from '@/lib/cliente'
import { dataBR, diaMes } from '@/lib/relogio'
import { nomeCategoria, nomeEmocao } from '@/lib/rotulos'
import { useSessao } from '@/stores/sessao'

const route = useRoute()
const router = useRouter()
const sessao = useSessao()
const id = computed(() => String(route.params.id))
const inicioPolling = Date.now()
let tentativa = 0

// Polling com espera crescente (2 s → 8 s), pausado com a aba oculta (comportamento padrão do vue-query) e com limite.
const q = useQuery({
  queryKey: computed(() => ['relatorio', id.value]),
  queryFn: () => api.relatorio(id.value),
  retry: false,
  refetchInterval: (query) => {
    const e = query.state.data?.estado
    if (e === 'concluido' || e === 'falhou') return false
    if (Date.now() - inicioPolling > 180_000) return false
    return Math.min(2000 + 1000 * tentativa++, 8000)
  },
})
const r = computed(() => q.data.value)
const naoEncontrado = computed(() => q.error.value instanceof ApiError && q.error.value.status === 404)
const emPreparo = computed(() => r.value?.estado === 'pendente' || r.value?.estado === 'processando')
const demorando = computed(() => emPreparo.value && !q.isFetching.value && Date.now() - inicioPolling > 180_000)

watch(() => r.value?.estado, (e) => { if (e === 'concluido' || e === 'falhou') cliente.lembrarRelatorioPendente(sessao.conta ?? '', null) })

const contagens = computed(() => (r.value?.contagens ?? {}) as { total?: number; rotulos?: Record<string, number>; categorias?: Record<string, number>; conflitos?: number })
const cobertura = computed(() => (r.value?.cobertura ?? {}) as { total?: number; sem_rotulo?: number; indisponivel?: number; classificada?: number })
const total = computed(() => contagens.value.total ?? 0)
const categorias = computed(() => Object.entries(contagens.value.categorias ?? {}).sort((a, b) => b[1] - a[1]))
const maxCat = computed(() => Math.max(1, ...categorias.value.map(([, n]) => n)))
const emocoes = computed(() => Object.entries(contagens.value.rotulos ?? {}).sort((a, b) => b[1] - a[1]).slice(0, 5))
const semClassificacao = computed(() => (cobertura.value.sem_rotulo ?? 0) + (cobertura.value.indisponivel ?? 0))
const geradoEm = computed(() => (r.value?.gerado_em ? dataBR(r.value.gerado_em.slice(0, 10)) : ''))

// L-08: a API não expõe a revisão ATUAL do diário; comparamos a contagem de Momentos do período (aproximação).
const agora = useQuery({
  queryKey: computed(() => ['momentos-periodo', id.value]),
  queryFn: () => api.momentos({ inicio: r.value!.periodo_inicio, fim: r.value!.periodo_fim, limite: 100 }),
  enabled: computed(() => r.value?.estado === 'concluido'),
})
const mudouDepois = computed(() => !!agora.data.value && !agora.data.value.proximo_cursor && (agora.data.value.itens ?? []).length !== total.value)

const etapa = (n: number) => {
  const e = r.value?.estado
  const feito = e === 'concluido' ? 3 : e === 'processando' ? 1 : 0
  return n <= feito ? 'feito' : n === feito + 1 ? 'andando' : 'espera'
}
async function gerarDeNovo() {
  if (!r.value) return
  const novo = await api.criarRelatorio(r.value.periodo_inicio, r.value.periodo_fim, !!r.value.estado_sintese, chaveRelatorio(r.value.periodo_inicio, r.value.periodo_fim, !!r.value.estado_sintese, true))
  cliente.lembrarRelatorioPendente(sessao.conta ?? '', novo.relatorio_id)
  await router.replace(`/relatorio/${novo.relatorio_id}`)
}
const imprimir = () => window.print()
</script>

<template>
  <LayoutApp :ajuda="r?.estado === 'concluido'">
    <CabecalhoTela titulo="Seu relatório" voltar-para="/relatorio" />

    <div v-if="q.isLoading.value" class="centro texto-suave" role="status">Carregando…</div>
    <div v-else-if="naoEncontrado" class="pilha"><p class="aviso-caixa" role="alert">Não encontramos este relatório.</p><Botao @click="router.replace('/relatorio')">Voltar</Botao></div>
    <div v-else-if="q.isError.value" class="pilha"><p class="aviso-caixa erro" role="alert">Não consegui carregar o relatório.</p><Botao @click="q.refetch()">Tentar de novo</Botao></div>

    <!-- preparando -->
    <div v-else-if="r && emPreparo" class="prep pilha centro">
      <Mascote :tamanho="110" />
      <h1>Preparando seu relatório</h1>
      <p class="texto-suave">{{ diaMes(r.periodo_inicio) }} a {{ dataBR(r.periodo_fim) }}</p>
      <ol class="etapas" aria-label="Etapas">
        <li :class="etapa(1)"><span class="bolinha" aria-hidden="true">{{ etapa(1) === 'feito' ? '✓' : '' }}</span>Pedido recebido</li>
        <li :class="etapa(2)"><span class="bolinha" aria-hidden="true">{{ etapa(2) === 'feito' ? '✓' : '' }}</span>Contando seus Momentos</li>
        <li :class="etapa(3)"><span class="bolinha" aria-hidden="true" />Relatório pronto</li>
      </ol>
      <p class="sr-only" role="status" aria-live="polite">{{ r.estado === 'pendente' ? 'Pedido recebido.' : 'Contando seus Momentos.' }}</p>
      <p class="texto-peq texto-suave">Pode levar alguns instantes. Você pode sair desta tela e o relatório continua sendo preparado.</p>
      <p v-if="demorando" class="aviso-caixa" role="status">Está demorando mais do que o normal. <button type="button" class="link-botao" @click="q.refetch()">Verificar agora</button></p>
      <Botao variante="secundario" @click="router.push('/inicio')">Voltar ao início</Botao>
    </div>

    <!-- falhou -->
    <div v-else-if="r?.estado === 'falhou'" class="pilha">
      <p class="aviso-caixa erro" role="alert">Não consegui preparar este relatório. Seus Momentos estão intactos.<template v-if="r.codigo_erro"> (código {{ r.codigo_erro }})</template></p>
      <Botao @click="gerarDeNovo">Gerar de novo</Botao>
    </div>

    <!-- pronto -->
    <div v-else-if="r" class="pronto pilha relatorio-print">
      <p class="texto-peq texto-suave">{{ diaMes(r.periodo_inicio) }} a {{ dataBR(r.periodo_fim) }} · gerado em {{ geradoEm }}</p>
      <p v-if="mudouDepois" class="aviso-caixa" role="status">Você registrou ou apagou Momentos desde então (comparação aproximada).
        <button type="button" class="link-botao" @click="gerarDeNovo">Gerar novo relatório</button></p>

      <div v-if="total === 0" class="cartao suave centro pilha"><h2>Nenhum Momento neste período</h2><p class="texto-suave">Quando você registrar Momentos no check-in, eles aparecem aqui.</p></div>
      <template v-else>
        <div class="cartao destaque"><strong class="grande">{{ total }}</strong> {{ total === 1 ? 'Momento' : 'Momentos' }}<span v-if="contagens.conflitos" class="texto-peq texto-suave"> · {{ contagens.conflitos }} envolvendo conflito</span></div>

        <section class="cartao" aria-labelledby="pc">
          <h2 id="pc" class="titulo-secao" style="margin-top: 0">Por categoria</h2>
          <ul class="lista-limpa">
            <li v-for="[c, n] in categorias" :key="c" class="barra-linha"><span>{{ nomeCategoria(c) }}</span><span class="barra" aria-hidden="true"><i :style="{ width: (n / maxCat) * 100 + '%' }" /></span><b>{{ n }}</b></li>
          </ul>
        </section>

        <section class="cartao" aria-labelledby="pe">
          <h2 id="pe" class="titulo-secao" style="margin-top: 0">Emoções mais frequentes</h2>
          <div v-if="emocoes.length" class="linha-acoes"><span v-for="[e, n] in emocoes" :key="e" class="chip">{{ nomeEmocao(e) }} · {{ n }}</span></div>
          <p v-else class="texto-peq texto-suave">Nenhuma emoção identificada neste período.</p>
          <p class="texto-peq texto-suave">Classificação automática: são inferências, não uma medida de intensidade.</p>
          <p v-if="semClassificacao" class="texto-peq">{{ semClassificacao }} {{ semClassificacao === 1 ? 'Momento ficou' : 'Momentos ficaram' }} sem classificação emocional.</p>
        </section>
      </template>

      <section class="cartao salvia" aria-labelledby="ps">
        <h2 id="ps" class="titulo-secao" style="margin-top: 0">Resumo escrito</h2>
        <p v-if="r.observacoes">{{ r.observacoes }}</p>
        <p v-else class="texto-peq texto-suave">{{ r.estado_sintese === 'indisponivel' || r.estado_sintese === 'falhou' ? 'O resumo escrito não está disponível agora. As contagens acima continuam valendo.' : 'Você não pediu o resumo escrito neste relatório.' }}</p>
      </section>

      <div class="pilha sem-print">
        <Botao @click="imprimir">Salvar em PDF</Botao>
        <RouterLink to="/inicio" class="link-botao centro">Voltar ao início</RouterLink>
      </div>
    </div>
  </LayoutApp>
</template>

<style scoped>
.prep { padding-top: 16px; align-items: stretch; }
.prep > svg { align-self: center; }
.etapas { list-style: none; margin: 8px 0; padding: 0; display: flex; flex-direction: column; gap: 12px; text-align: left; }
.etapas li { display: flex; align-items: center; gap: 12px; padding: 12px 14px; background: var(--cor-superficie); border-radius: 14px; border: 1px solid var(--cor-linha); }
.bolinha { width: 22px; height: 22px; border-radius: 50%; border: 2px solid var(--cor-linha); display: grid; place-items: center; font-size: 0.75rem; color: #fff; }
.etapas .feito .bolinha { background: var(--cor-ok); border-color: var(--cor-ok); }
.etapas .andando .bolinha { border-color: var(--cor-primaria); border-top-color: transparent; animation: gira 1s linear infinite; }
.etapas .espera { color: var(--cor-texto-suave); }
@keyframes gira { to { transform: rotate(360deg); } }
.grande { font-size: 2rem; }
.destaque { display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; }
.barra-linha { display: grid; grid-template-columns: 9.5rem 1fr 2rem; align-items: center; gap: 10px; font-size: 0.9375rem; }
.barra { height: 10px; background: var(--cor-superficie-2); border-radius: 99px; overflow: hidden; }
.barra i { display: block; height: 100%; background: var(--cor-primaria); }
.barra-linha b { text-align: right; }
</style>
