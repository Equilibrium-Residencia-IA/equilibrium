<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { LoginIndisponivel } from '@/api/auth'
import { RedeError } from '@/api/erros'
import Botao from '@/components/Botao.vue'
import CabecalhoTela from '@/components/CabecalhoTela.vue'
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

const emailInvalido = computed(() => tocou.value && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.value.trim()))
const senhaCurta = computed(() => tocou.value && senha.value.length < 8)

function mensagemDe(e: unknown): string {
  if (e instanceof LoginIndisponivel) {
    if (e.message === 'email-existe') return 'Já existe uma conta com este e-mail. Entre ou recupere a senha.'
    if (e.message === 'api-sem-login') return 'A API em execução ainda não tem o cadastro (reinicie-a com o código novo).'
    if (e.message === 'email_invalido' || e.message === 'senha_fraca') return e.detalhe || 'Confira o e-mail e a senha.'
    return 'Não foi possível criar a conta agora. Tente de novo.'
  }
  if (e instanceof RedeError || e instanceof TypeError) return 'Sem conexão com a API. Confira se ela está rodando e tente de novo.'
  return 'Não foi possível criar a conta agora. Tente de novo.'
}

async function criar() {
  tocou.value = true
  if (emailInvalido.value || senhaCurta.value || !email.value.trim()) return
  carregando.value = true
  erro.value = ''
  try {
    await sessao.cadastrar(email.value, senha.value)
    // Conta nova: o guard leva aos Termos antes de qualquer outra tela.
    await router.replace(typeof route.query.voltar === 'string' ? route.query.voltar : '/inicio')
  } catch (e) {
    erro.value = mensagemDe(e)
  } finally {
    carregando.value = false
  }
}
</script>

<template>
  <CabecalhoTela titulo="Criar conta" voltar-para="/login" />
  <form class="corpo pilha" novalidate @submit.prevent="criar">
    <p class="texto-suave">Use um e-mail e uma senha. Depois você lê e aceita os termos e responde algumas perguntas para eu te conhecer melhor.</p>
    <div>
      <label class="rotulo-campo" for="email">E-mail</label>
      <input id="email" v-model="email" class="campo" type="text" inputmode="email" autocomplete="email" placeholder="voce@email.com" :aria-invalid="emailInvalido" aria-describedby="e-email" />
      <p v-if="emailInvalido" id="e-email" class="erro-campo">Informe um e-mail válido.</p>
    </div>
    <div>
      <label class="rotulo-campo" for="senha">Senha</label>
      <div class="senha">
        <input id="senha" v-model="senha" class="campo" :type="mostrar ? 'text' : 'password'" autocomplete="new-password" placeholder="Pelo menos 8 caracteres" :aria-invalid="senhaCurta" aria-describedby="e-senha" />
        <button type="button" class="olho" :aria-label="mostrar ? 'Ocultar senha' : 'Mostrar senha'" :aria-pressed="mostrar" @click="mostrar = !mostrar">{{ mostrar ? 'Ocultar' : 'Mostrar' }}</button>
      </div>
      <p id="e-senha" class="texto-peq" :class="senhaCurta ? 'erro-campo' : 'texto-suave'">Use pelo menos 8 caracteres.</p>
    </div>
    <p v-if="erro" class="aviso-caixa erro" role="alert">{{ erro }}</p>
    <Botao tipo="submit" :carregando="carregando">Criar conta</Botao>
    <p class="centro texto-peq texto-suave">Já tem conta? <RouterLink to="/login">Entrar</RouterLink></p>
  </form>
</template>

<style scoped>
.corpo { padding: 12px 24px 32px; overflow-y: auto; }
.senha { position: relative; }
.senha .campo { padding-right: 96px; }
.olho { position: absolute; right: 4px; top: 50%; transform: translateY(-50%); min-height: var(--alvo-min); padding: 0 12px; background: none; border: 0; font-weight: 700; color: var(--cor-primaria); }
</style>
