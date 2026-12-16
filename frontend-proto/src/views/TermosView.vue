<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ApiError } from '@/api/erros'
import Botao from '@/components/Botao.vue'
import FolhaInferior from '@/components/FolhaInferior.vue'
import Mascote from '@/components/Mascote.vue'
import { useSessao } from '@/stores/sessao'

const sessao = useSessao()
const router = useRouter()
const route = useRoute()
// Os dois consentimentos são separados e NUNCA vêm pré-marcados (dado de saúde é sensível, §6).
const termos = ref(false)
const saude = ref(false)
const sairAberto = ref(false)
const pronto = computed(() => termos.value && saude.value)
const enviando = ref(false)
const erro = ref('')

/** O aceite só vale quando a API confirma. Em falha, a pessoa fica aqui, com os campos marcados, e pode tentar de novo. */
async function aceitar() {
  if (!pronto.value || !sessao.conta || enviando.value) return
  enviando.value = true
  erro.value = ''
  try {
    await sessao.aceitarTermos()
  } catch (e) {
    erro.value = e instanceof ApiError && e.status === 404
      ? 'O servidor ainda não tem o registro de aceite. Atualize e reinicie a API local e tente de novo.'
      : e instanceof Error ? e.message : 'Não consegui registrar o aceite agora. Tente de novo.'
    enviando.value = false
    return
  }
  await sessao.carregar().catch(() => {})
  enviando.value = false
  await router.replace(typeof route.query.voltar === 'string' ? route.query.voltar : '/inicio')
}
async function sair() {
  sessao.sair()
  await router.replace('/login')
}
</script>

<template>
  <div class="pagina">
    <header class="cab">
      <Mascote :tamanho="56" />
      <div>
        <h1>Antes de começar</h1>
        <p class="texto-suave texto-peq">Leia e aceite para continuar</p>
      </div>
    </header>

    <div class="rolagem pilha">
      <section class="cartao suave" aria-labelledby="resumo">
        <h2 id="resumo" class="titulo-secao" style="margin-top: 0">Resumo dos termos</h2>
        <ul class="pontos">
          <li>Não fazemos diagnóstico nem substituímos um profissional de saúde.</li>
          <li>Suas conversas são sensíveis: só as usamos com o seu consentimento, e você pode apagar tudo quando quiser.</li>
          <li>Se houver sinais de risco, mostramos o CVV 188, o SAMU 192 e serviços próximos de você.</li>
          <li>Sua localização só é usada com a sua permissão, para uma busca, e não é guardada.</li>
        </ul>
        <RouterLink to="/termos/completos" class="link-botao">Ler os termos completos</RouterLink>
      </section>

      <label class="opcao quadrada" :class="{ marcada: termos }">
        <span>Li e aceito os Termos de Uso e a Política de Privacidade.</span>
        <input v-model="termos" type="checkbox" aria-describedby="porque" />
        <span class="marca" aria-hidden="true"><svg v-if="termos" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5 9-10" /></svg></span>
      </label>
      <label class="opcao quadrada" :class="{ marcada: saude }">
        <span>Autorizo o uso dos meus dados de saúde e bem-estar para o funcionamento do app, conforme descrito nos termos.</span>
        <input v-model="saude" type="checkbox" aria-describedby="porque" />
        <span class="marca" aria-hidden="true"><svg v-if="saude" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5 9-10" /></svg></span>
      </label>

      <p v-if="sessao.consentimentoIndisponivel && !erro" class="aviso-caixa erro" role="alert">
        O servidor ainda não tem o registro de aceite. Atualize e reinicie a API local.
      </p>
      <p v-if="erro" class="aviso-caixa erro" role="alert">{{ erro }}</p>
      <Botao :desabilitado="!pronto" :carregando="enviando" @click="aceitar">Aceitar e continuar</Botao>
      <p id="porque" class="centro texto-peq texto-suave" role="status">
        {{ pronto ? 'Tudo certo.' : 'O botão libera quando você marcar as duas autorizações.' }}
      </p>
      <p class="centro texto-peq texto-suave">
        Sem o aceite não é possível usar o Equilibrium.
        <button type="button" class="link-botao" @click="sairAberto = true">Sair</button>
      </p>
      <p class="centro texto-peq texto-suave">Seu aceite fica registrado na sua conta, com a versão dos termos e a data.</p>
    </div>

    <FolhaInferior v-if="sairAberto" titulo="Sair sem aceitar?" @fechar="sairAberto = false">
      <p class="texto-suave">Você volta ao login e nada é guardado. Dá para aceitar depois.</p>
      <Botao data-foco-inicial variante="secundario" @click="sairAberto = false">Continuar aqui</Botao>
      <Botao @click="sair">Sair</Botao>
    </FolhaInferior>
  </div>
</template>

<style scoped>
.pagina { flex: 1; min-height: 0; display: flex; flex-direction: column; }
.cab { display: flex; align-items: center; gap: 12px; padding: 18px 20px 6px; }
.rolagem { flex: 1; overflow-y: auto; padding: 8px 20px 24px; }
.pontos { margin: 0 0 8px; padding-left: 20px; display: flex; flex-direction: column; gap: 8px; font-size: 0.9375rem; }
</style>
