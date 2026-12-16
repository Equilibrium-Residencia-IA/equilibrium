<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import * as api from '@/api/endpoints'
import { ApiError, ehRedeError } from '@/api/erros'
import Botao from '@/components/Botao.vue'
import CabecalhoTela from '@/components/CabecalhoTela.vue'
import FolhaInferior from '@/components/FolhaInferior.vue'
import LayoutApp from '@/components/LayoutApp.vue'
import * as cliente from '@/lib/cliente'
import { dataBR } from '@/lib/relogio'
import { useSessao } from '@/stores/sessao'

const sessao = useSessao()
const router = useRouter()
const aceite = computed(() => sessao.aceite)

// Exportação
const exportando = ref(false)
const exportacao = ref<{ id: string; estado: string; url: string } | null>(null)
const msgExport = ref('')
async function exportar() {
  exportando.value = true; msgExport.value = ''
  try {
    const r = await api.exportarDados()
    // O conteúdo vira um arquivo local; não é guardado em estado persistente nem mostrado no painel dev.
    const blob = new Blob([JSON.stringify(r.dados, null, 2)], { type: 'application/json' })
    if (exportacao.value) URL.revokeObjectURL(exportacao.value.url)
    exportacao.value = { id: r.id, estado: r.estado ?? 'pronta', url: URL.createObjectURL(blob) }
  } catch (e) {
    msgExport.value = e instanceof ApiError && e.status === 404 ? 'A exportação não está habilitada neste ambiente.' : ehRedeError(e) ? 'Sem internet agora. Tente de novo.' : e instanceof ApiError ? e.message : 'Não consegui preparar a cópia agora.'
  } finally { exportando.value = false }
}

// Sair
const sairAberto = ref(false)
async function sair() { sessao.sair(); await router.replace('/login') }

// Apagar conta: 2 passos (digitar APAGAR), com "exportar antes" dentro do fluxo
const apagar = ref<{ passo: 0 | 1 | 2; texto: string; erro: string; enviando: boolean; estado: string }>({ passo: 0, texto: '', erro: '', enviando: false, estado: '' })
const podeApagar = computed(() => apagar.value.texto.trim().toUpperCase() === 'APAGAR')
async function confirmarApagar() {
  const a = apagar.value
  a.enviando = true; a.erro = ''
  try {
    const r = await api.excluirConta()
    a.estado = r.estado ?? 'solicitada'
    a.passo = 2
  } catch (e) {
    a.erro = e instanceof ApiError && e.status === 404 ? 'A exclusão de conta não está habilitada neste ambiente.' : ehRedeError(e) ? 'Sem internet agora. Nada foi apagado. Tente de novo.' : e instanceof ApiError ? e.message : 'Não consegui apagar agora. Nada foi apagado.'
  } finally { a.enviando = false }
}
async function terminarExclusao() {
  const conta = sessao.conta
  sessao.sair()
  if (conta) cliente.apagarDadosDaConta(conta)
  await router.replace('/login')
}
const concluida = computed(() => /conclu|apagad|excluid/i.test(apagar.value.estado))
</script>

<template>
  <LayoutApp>
    <CabecalhoTela titulo="Ajustes e privacidade" voltar-para="/inicio" />

    <h2 class="titulo-secao">Conta</h2>
    <div class="cartao pilha">
      <div class="linha dist"><span><strong>{{ sessao.nome ?? 'Você' }}</strong><br /><span class="texto-peq texto-suave">Conta {{ sessao.conta }} (a API não devolve e-mail)</span></span></div>
      <button type="button" class="item" @click="sairAberto = true"><span>Sair da conta</span><span aria-hidden="true">›</span></button>
    </div>

    <h2 class="titulo-secao">Privacidade</h2>
    <div class="cartao pilha">
      <RouterLink class="item" to="/termos/completos"><span>Termos e Política de Privacidade</span><span aria-hidden="true">›</span></RouterLink>
      <button type="button" class="item" :disabled="exportando" @click="exportar">
        <span>Exportar meus dados<br /><span class="texto-peq texto-suave">Receba uma cópia dos seus dados</span></span><span aria-hidden="true">{{ exportando ? '…' : '›' }}</span>
      </button>
      <div v-if="exportacao" class="aviso-caixa" role="status">Pedido de cópia: <strong>{{ exportacao.estado }}</strong>.
        <a :href="exportacao.url" download="equilibrium-meus-dados.json" class="link-botao">Baixar o arquivo</a></div>
      <p v-if="msgExport" class="aviso-caixa erro" role="alert">{{ msgExport }}</p>
    </div>

    <h2 class="titulo-secao">Sobre</h2>
    <p class="texto-peq texto-suave">Versão do app {{ cliente.VERSAO_APP }} · Termos aceitos: {{ aceite ? `versão ${aceite.versao} em ${dataBR(aceite.em)}` : 'ainda não' }}</p>

    <h2 class="titulo-secao perigo-t">Zona de risco</h2>
    <Botao variante="perigo-contorno" @click="apagar = { passo: 1, texto: '', erro: '', enviando: false, estado: '' }">Apagar minha conta</Botao>

    <FolhaInferior v-if="sairAberto" titulo="Sair da conta?" @fechar="sairAberto = false">
      <p class="texto-suave">Isto limpa o acesso e os dados temporários deste navegador. Seus dados na conta continuam guardados.</p>
      <Botao data-foco-inicial variante="secundario" @click="sairAberto = false">Ficar</Botao>
      <Botao @click="sair">Sair da conta</Botao>
    </FolhaInferior>

    <FolhaInferior v-if="apagar.passo === 1" titulo="Apagar sua conta?" :fechar-ao-tocar-fora="!apagar.enviando" @fechar="apagar.passo = 0">
      <p class="texto-suave">Isso apaga seu cadastro, suas conversas, seus Momentos, suas Memórias e seus relatórios. Não dá para desfazer.</p>
      <Botao variante="secundario" :carregando="exportando" @click="exportar">Exportar meus dados antes</Botao>
      <p v-if="exportacao" class="texto-peq" role="status">Cópia pronta: <a :href="exportacao.url" download="equilibrium-meus-dados.json" class="link-botao">baixar o arquivo</a></p>
      <div>
        <label class="rotulo-campo" for="conf">Para confirmar, digite APAGAR</label>
        <input id="conf" v-model="apagar.texto" class="campo" autocomplete="off" autocapitalize="characters" />
      </div>
      <p v-if="apagar.erro" class="aviso-caixa erro" role="alert">{{ apagar.erro }}</p>
      <Botao data-foco-inicial variante="secundario" :desabilitado="apagar.enviando" @click="apagar.passo = 0">Cancelar</Botao>
      <Botao variante="perigo" :desabilitado="!podeApagar" :carregando="apagar.enviando" @click="confirmarApagar">Apagar minha conta</Botao>
    </FolhaInferior>

    <FolhaInferior v-if="apagar.passo === 2" titulo="Pedido de exclusão recebido" :fechar-ao-tocar-fora="false" @fechar="terminarExclusao">
      <ol class="etapas" aria-label="Etapas da exclusão">
        <li class="feito"><span aria-hidden="true">✓</span> Pedido recebido</li>
        <li :class="concluida ? 'feito' : 'andando'"><span aria-hidden="true">{{ concluida ? '✓' : '…' }}</span> Apagando conversas, Momentos, Memórias e relatórios</li>
      </ol>
      <p class="texto-suave" role="status">Estado informado pela API: {{ apagar.estado }}. Depois do pedido, a conta deixa de responder.</p>
      <Botao data-foco-inicial @click="terminarExclusao">Sair</Botao>
    </FolhaInferior>
  </LayoutApp>
</template>

<style scoped>
.item { display: flex; justify-content: space-between; align-items: center; gap: 12px; min-height: var(--alvo-min); background: none; border: 0; padding: 6px 0; text-align: left; text-decoration: none; color: inherit; font-weight: 700; width: 100%; }
.item + .item, .item + div { border-top: 1px solid var(--cor-linha); padding-top: 12px; }
.dist { justify-content: space-between; }
.perigo-t { color: var(--cor-terracota); }
.etapas { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.etapas li { display: flex; gap: 10px; align-items: center; }
.feito span { color: var(--cor-ok); font-weight: 800; }
</style>
