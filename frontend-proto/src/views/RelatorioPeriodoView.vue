<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import * as api from '@/api/endpoints'
import { ApiError, ehRedeError } from '@/api/erros'
import Botao from '@/components/Botao.vue'
import CabecalhoTela from '@/components/CabecalhoTela.vue'
import LayoutApp from '@/components/LayoutApp.vue'
import { chaveRelatorio } from '@/lib/chaves'
import * as cliente from '@/lib/cliente'
import { dataBR, diasNoPeriodo, diaMes, esteMes, fusoEmUso, hoje, ultimosDias } from '@/lib/relogio'
import { useSessao } from '@/stores/sessao'

type Atalho = '7' | '30' | 'mes' | 'datas'
const sessao = useSessao()
const router = useRouter()
const conta = sessao.conta ?? ''
const lembrado = cliente.ultimoPeriodo(conta)
const atalho = ref<Atalho>((lembrado?.atalho as Atalho) ?? '30')
const inicio = ref(lembrado?.inicio ?? ultimosDias(30).inicio)
const fim = ref(lembrado?.fim ?? ultimosDias(30).fim)
const sintese = ref(false)
const gerando = ref(false)
const erro = ref('')
const limites = useQuery({ queryKey: ['limites'], queryFn: api.limites, staleTime: 60_000 })
const anteriores = useQuery({ queryKey: ['relatorios'], queryFn: () => api.relatorios() })

function escolher(a: Atalho) {
  atalho.value = a
  if (a === 'datas') return
  const p = a === '7' ? ultimosDias(7) : a === '30' ? ultimosDias(30) : esteMes()
  inicio.value = p.inicio; fim.value = p.fim
}
// Datas escolhidas à mão: o atalho passa a ser "datas".
const aoEditarData = () => { atalho.value = 'datas' }

const maxDias = computed(() => limites.data.value?.relatorio_max_dias ?? 366)
const dias = computed(() => (inicio.value && fim.value ? diasNoPeriodo({ inicio: inicio.value, fim: fim.value }) : 0))
const problema = computed(() => {
  if (!inicio.value || !fim.value) return 'Escolha as duas datas.'
  if (fim.value < inicio.value) return 'A data final não pode ser anterior à inicial.'
  if (fim.value > hoje()) return 'O período não pode passar de hoje.'
  if (dias.value > maxDias.value) return `O período pode ter no máximo ${maxDias.value} dias.`
  return ''
})
const pendente = computed(() => cliente.relatorioPendente(conta))

async function gerar() {
  if (problema.value) return
  gerando.value = true; erro.value = ''
  try {
    // Mesma chave para o mesmo pedido: repetir devolve o MESMO id, nunca um relatório duplicado.
    const r = await api.criarRelatorio(inicio.value, fim.value, sintese.value, chaveRelatorio(inicio.value, fim.value, sintese.value))
    cliente.lembrarPeriodo(conta, { inicio: inicio.value, fim: fim.value, atalho: atalho.value })
    cliente.lembrarRelatorioPendente(conta, r.relatorio_id)
    await router.push(`/relatorio/${r.relatorio_id}`)
  } catch (e) {
    erro.value = ehRedeError(e) ? 'Sem internet agora. Tente de novo quando voltar.' : e instanceof ApiError ? e.message : 'Não consegui pedir o relatório.'
  } finally { gerando.value = false }
}
const rotuloEstado = (e: string) => ({ pendente: 'Na fila', processando: 'Preparando', concluido: 'Pronto', falhou: 'Não deu certo' }[e] ?? e)
</script>

<template>
  <LayoutApp>
    <CabecalhoTela titulo="Seu relatório" voltar-para="/inicio" />
    <p class="texto-suave">Escolha o período que quer ver.</p>

    <router-link v-if="pendente" :to="`/relatorio/${pendente}`" class="aviso-caixa retomar">Você tem um relatório sendo preparado. Toque para continuar.</router-link>

    <div class="chips" role="group" aria-label="Período">
      <button v-for="[k, n] in ([['7', 'Últimos 7 dias'], ['30', 'Últimos 30 dias'], ['mes', 'Este mês'], ['datas', 'Escolher datas']] as [Atalho, string][])" :key="k" type="button" class="atalho" :class="{ on: atalho === k }" :aria-pressed="atalho === k" @click="escolher(k)">{{ n }}</button>
    </div>

    <div class="linha-acoes datas">
      <div><label class="rotulo-campo" for="de">De</label><input id="de" v-model="inicio" class="campo" type="date" :max="hoje()" :aria-invalid="!!problema" @input="aoEditarData" /></div>
      <div><label class="rotulo-campo" for="ate">Até</label><input id="ate" v-model="fim" class="campo" type="date" :max="hoje()" :aria-invalid="!!problema" @input="aoEditarData" /></div>
    </div>
    <p v-if="problema" class="erro-campo" role="alert">{{ problema }}</p>
    <p v-else class="texto-peq texto-suave" role="status">Período: {{ diaMes(inicio) }} a {{ dataBR(fim) }} ({{ dias }} {{ dias === 1 ? 'dia' : 'dias' }}, datas no fuso {{ fusoEmUso() }})</p>

    <label class="opcao quadrada sint" :class="{ marcada: sintese }"><span>Incluir resumo escrito</span><input v-model="sintese" type="checkbox" /><span class="marca" aria-hidden="true"><svg v-if="sintese" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5 9-10" /></svg></span></label>

    <section class="cartao salvia pilha" aria-labelledby="oq">
      <h2 id="oq" class="texto-peq">O que aparece no relatório</h2>
      <ul class="pontos">
        <li>Quantos Momentos você registrou</li><li>Momentos por categoria</li><li>Emoções mais frequentes (classificação automática)</li><li>Um resumo escrito, quando disponível</li>
      </ul>
    </section>

    <p v-if="erro" class="aviso-caixa erro" role="alert">{{ erro }}</p>
    <Botao :desabilitado="!!problema" :carregando="gerando" @click="gerar">Gerar relatório</Botao>

    <template v-if="(anteriores.data.value?.itens ?? []).length">
      <h2 class="titulo-secao">Relatórios anteriores</h2>
      <ul class="lista-limpa">
        <li v-for="r in anteriores.data.value?.itens" :key="r.id">
          <RouterLink :to="`/relatorio/${r.id}`" class="cartao ant">
            <span>{{ diaMes(r.periodo_inicio) }} a {{ dataBR(r.periodo_fim) }}</span><span class="chip">{{ rotuloEstado(r.estado) }}</span>
          </RouterLink>
        </li>
      </ul>
    </template>
  </LayoutApp>
</template>

<style scoped>
.chips { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0; }
.atalho { min-height: var(--alvo-min); padding: 6px 14px; border-radius: 999px; border: 1.5px solid var(--cor-linha); background: var(--cor-superficie); font-weight: 700; }
.atalho.on { background: var(--cor-primaria); color: #fff; border-color: var(--cor-primaria); }
.datas > div { flex: 1; min-width: 130px; }
.sint { margin: 12px 0; }
.pontos { margin: 0; padding-left: 18px; font-size: 0.875rem; display: flex; flex-direction: column; gap: 4px; }
.ant { display: flex; justify-content: space-between; align-items: center; text-decoration: none; color: inherit; min-height: var(--alvo-min); }
.retomar { display: block; margin-bottom: 8px; font-weight: 700; text-decoration: none; }
</style>
