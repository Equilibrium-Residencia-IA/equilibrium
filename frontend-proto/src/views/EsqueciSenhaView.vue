<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import * as auth from '@/api/auth'
import { LoginIndisponivel } from '@/api/auth'
import { RedeError } from '@/api/erros'
import Botao from '@/components/Botao.vue'
import CabecalhoTela from '@/components/CabecalhoTela.vue'

const router = useRouter()
// 1 = pedir o código; 2 = informar o código e a nova senha; 3 = pronto.
const passo = ref<1 | 2 | 3>(1)
const email = ref('')
const codigo = ref('')
const senha = ref('')
const mostrar = ref(false)
const carregando = ref(false)
const erro = ref('')
const tocou = ref(false)
/** Só no modo local: a API devolve o código no lugar do e-mail (o envio de e-mail ainda não existe). */
const codigoLocal = ref(false)

const emailInvalido = computed(() => tocou.value && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.value.trim()))
const senhaCurta = computed(() => tocou.value && senha.value.length < 8)

function mensagemDe(e: unknown): string {
  if (e instanceof LoginIndisponivel) {
    if (e.message === 'token_invalido' || e.message === 'senha_fraca') return e.detalhe
    if (e.message === 'api-sem-login') return 'A API em execução ainda não tem a recuperação de senha (reinicie-a com o código novo).'
  }
  if (e instanceof RedeError || e instanceof TypeError) return 'Sem conexão com a API. Confira se ela está rodando e tente de novo.'
  return 'Não foi possível agora. Tente de novo.'
}

async function pedir() {
  tocou.value = true
  if (emailInvalido.value || !email.value.trim()) return
  carregando.value = true
  erro.value = ''
  try {
    const recebido = await auth.esquecerSenha(email.value)
    codigoLocal.value = recebido !== null
    codigo.value = recebido ?? ''
    tocou.value = false
    passo.value = 2
  } catch (e) {
    erro.value = mensagemDe(e)
  } finally {
    carregando.value = false
  }
}

async function redefinir() {
  tocou.value = true
  if (senhaCurta.value || !codigo.value.trim()) return
  carregando.value = true
  erro.value = ''
  try {
    await auth.redefinirSenha(codigo.value.trim(), senha.value)
    passo.value = 3
  } catch (e) {
    erro.value = mensagemDe(e)
  } finally {
    carregando.value = false
  }
}
</script>

<template>
  <CabecalhoTela titulo="Esqueci minha senha" voltar-para="/login" />
  <div class="corpo pilha">
    <form v-if="passo === 1" class="pilha" novalidate @submit.prevent="pedir">
      <p class="texto-suave">Informe o e-mail da sua conta para criar uma senha nova.</p>
      <div>
        <label class="rotulo-campo" for="email">E-mail</label>
        <input id="email" v-model="email" class="campo" type="text" inputmode="email" autocomplete="email" placeholder="voce@email.com" :aria-invalid="emailInvalido" aria-describedby="e-email" />
        <p v-if="emailInvalido" id="e-email" class="erro-campo">Informe um e-mail válido.</p>
      </div>
      <p v-if="erro" class="aviso-caixa erro" role="alert">{{ erro }}</p>
      <Botao tipo="submit" :carregando="carregando">Continuar</Botao>
    </form>

    <form v-else-if="passo === 2" class="pilha" novalidate @submit.prevent="redefinir">
      <p v-if="codigoLocal" class="aviso-caixa">
        Modo local: o envio de e-mail ainda não existe, então o código já veio preenchido abaixo.
      </p>
      <p v-else class="texto-suave">
        Se existir uma conta com este e-mail, ela receberá um código para criar a senha nova. O envio de e-mail ainda não está ativo neste ambiente.
      </p>
      <div>
        <label class="rotulo-campo" for="codigo">Código</label>
        <input id="codigo" v-model="codigo" class="campo" type="text" autocomplete="one-time-code" autocapitalize="off" spellcheck="false" />
      </div>
      <div>
        <label class="rotulo-campo" for="senha">Senha nova</label>
        <div class="senha">
          <input id="senha" v-model="senha" class="campo" :type="mostrar ? 'text' : 'password'" autocomplete="new-password" placeholder="Pelo menos 8 caracteres" :aria-invalid="senhaCurta" aria-describedby="e-senha" />
          <button type="button" class="olho" :aria-label="mostrar ? 'Ocultar senha' : 'Mostrar senha'" :aria-pressed="mostrar" @click="mostrar = !mostrar">{{ mostrar ? 'Ocultar' : 'Mostrar' }}</button>
        </div>
        <p id="e-senha" class="texto-peq" :class="senhaCurta ? 'erro-campo' : 'texto-suave'">Use pelo menos 8 caracteres.</p>
      </div>
      <p v-if="erro" class="aviso-caixa erro" role="alert">{{ erro }}</p>
      <Botao tipo="submit" :carregando="carregando">Salvar senha nova</Botao>
    </form>

    <div v-else class="pilha">
      <p class="aviso-caixa" role="status">Senha atualizada. As outras sessões desta conta foram encerradas.</p>
      <Botao @click="router.replace('/login')">Entrar</Botao>
    </div>
  </div>
</template>

<style scoped>
.corpo { padding: 12px 24px 32px; overflow-y: auto; }
.senha { position: relative; }
.senha .campo { padding-right: 96px; }
.olho { position: absolute; right: 4px; top: 50%; transform: translateY(-50%); min-height: var(--alvo-min); padding: 0 12px; background: none; border: 0; font-weight: 700; color: var(--cor-primaria); }
</style>
