<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { CONTAS_SEED, LOGIN_LOCAL, LoginIndisponivel } from '@/api/auth'
import { REMOTO } from '@/api/remoto'
import { RedeError } from '@/api/erros'
import Botao from '@/components/Botao.vue'
import Mascote from '@/components/Mascote.vue'
import { registro } from '@/dev/registro'
import { useSessao } from '@/stores/sessao'

const sessao = useSessao()
const router = useRouter()
const route = useRoute()
const email = ref('')
const senha = ref('')
const mostrar = ref(false)
const carregando = ref(false)
const erro = ref('')
const tocou = ref(false)

const expirou = computed(() => route.query.expirou === '1')
const emailInvalido = computed(() => tocou.value && !email.value.trim())
const senhaInvalida = computed(() => tocou.value && !senha.value)

function mensagemDe(e: unknown): string {
  if (e instanceof LoginIndisponivel) {
    if (e.message === 'senha-incorreta') return 'E-mail ou senha incorretos.'
    if (e.message === 'bloqueada') return 'Muitas tentativas. Espere alguns minutos e tente de novo.'
    if (e.message === 'api-sem-login') return 'A API em execução ainda não tem o login (reinicie-a com o código novo).'
    if (e.message === 'dev-indisponivel') return 'O modo local não está ativo na API (ENVIRONMENT=local). Sem ele não há como usar o token de DEV.'
    return 'Não foi possível entrar agora. Tente de novo.'
  }
  if (e instanceof RedeError || e instanceof TypeError) return 'Sem conexão com a API. Confira se ela está rodando e tente de novo.'
  return 'Não foi possível entrar agora. Tente de novo.'
}

async function entrar(fazer: () => Promise<void>) {
  carregando.value = true
  erro.value = ''
  try {
    await fazer()
    await router.replace(typeof route.query.voltar === 'string' ? route.query.voltar : '/inicio')
  } catch (e) {
    erro.value = mensagemDe(e)
  } finally {
    carregando.value = false
  }
}

function enviar() {
  tocou.value = true
  if (!email.value.trim() || !senha.value) return
  void entrar(() => sessao.entrarComCredenciais(email.value, senha.value))
}
</script>

<template>
  <div class="login">
    <form class="pilha" novalidate @submit.prevent="enviar">
      <div class="marca centro">
        <Mascote :tamanho="96" />
        <h1>Equilibrium</h1>
        <p class="texto-suave">Entre para continuar de onde parou.</p>
      </div>

      <p v-if="expirou" class="aviso-caixa" role="alert">Sua sessão terminou. Entre de novo: o que você já tinha escrito continua guardado nesta aba.</p>

      <div>
        <label class="rotulo-campo" for="email">E-mail</label>
        <input id="email" v-model="email" class="campo" type="text" inputmode="email" autocomplete="email" placeholder="voce@email.com" :aria-invalid="emailInvalido" aria-describedby="e-email" />
        <p v-if="emailInvalido" id="e-email" class="erro-campo">Informe seu e-mail.</p>
      </div>
      <div>
        <label class="rotulo-campo" for="senha">Senha</label>
        <div class="senha">
          <input id="senha" v-model="senha" class="campo" :type="mostrar ? 'text' : 'password'" autocomplete="current-password" placeholder="••••••••" :aria-invalid="senhaInvalida" aria-describedby="e-senha" />
          <button type="button" class="olho" :aria-label="mostrar ? 'Ocultar senha' : 'Mostrar senha'" :aria-pressed="mostrar" @click="mostrar = !mostrar">{{ mostrar ? 'Ocultar' : 'Mostrar' }}</button>
        </div>
        <p v-if="senhaInvalida" id="e-senha" class="erro-campo">Informe sua senha.</p>
        <RouterLink class="esqueci" to="/esqueci-senha">Esqueci minha senha</RouterLink>
      </div>

      <p v-if="erro" class="aviso-caixa erro" role="alert">{{ erro }}</p>
      <Botao tipo="submit" :carregando="carregando">Entrar</Botao>
      <p class="centro texto-peq texto-suave">Ainda não tem conta? <RouterLink to="/criar-conta">Criar conta</RouterLink></p>

      <section v-if="registro.modoLocal !== false && !REMOTO" class="cartao suave pilha" aria-labelledby="t-seed">
        <h2 id="t-seed" class="texto-peq">Modo local</h2>
        <p class="texto-peq">Conta de teste: <strong>{{ LOGIN_LOCAL.email }}</strong> / <strong>{{ LOGIN_LOCAL.senha }}</strong> (a conta {{ LOGIN_LOCAL.conta }}, com dados de exemplo).</p>
        <Botao variante="secundario" :carregando="carregando" @click="entrar(() => sessao.entrarComCredenciais(LOGIN_LOCAL.email, LOGIN_LOCAL.senha))">Entrar com a conta de teste</Botao>
        <p class="texto-peq texto-suave">Ou escolha uma conta de seed pelo token de DEV (só existe com ENVIRONMENT=local).</p>
        <div class="linha-acoes">
          <Botao v-for="c in CONTAS_SEED" :key="c" variante="secundario" :bloco="false" :carregando="carregando" @click="entrar(() => sessao.entrarDev(c))">{{ c }}</Botao>
        </div>
      </section>
    </form>
  </div>
</template>

<style scoped>
.login { flex: 1; overflow-y: auto; padding: 24px 24px 32px; }
.marca { display: flex; flex-direction: column; align-items: center; gap: 4px; margin-bottom: 8px; }
.senha { position: relative; }
.senha .campo { padding-right: 96px; }
.olho { position: absolute; right: 4px; top: 50%; transform: translateY(-50%); min-height: var(--alvo-min); padding: 0 12px; background: none; border: 0; font-weight: 700; color: var(--cor-primaria); }
.esqueci { display: inline-block; margin-top: 6px; font-size: var(--fs-peq); font-weight: 700; padding: 10px 0; min-height: var(--alvo-min); }
</style>
