<script setup lang="ts">
import CabecalhoTela from '@/components/CabecalhoTela.vue'
import Selo from '@/components/Selo.vue'
</script>
<template>
  <CabecalhoTela titulo="Termos e Política de Privacidade" />
  <div class="texto pilha">
    <p><Selo /> <span class="texto-peq texto-suave">Texto de protótipo: o jurídico ainda não definiu a versão final.</span></p>
    <h2>O que o Equilibrium é</h2>
    <p>Um diário de apoio emocional. Ele não faz diagnóstico, não indica tratamento e não substitui um profissional de saúde.</p>
    <h2>Dados que você registra</h2>
    <p>Suas conversas e o que você declara são dados sensíveis. Só os usamos para o funcionamento do app e com o seu consentimento. Você pode editar, arquivar e apagar seus Momentos e suas Memórias, e pedir uma cópia ou a exclusão dos seus dados em Ajustes.</p>
    <h2>Envio a provedores</h2>
    <p>Para responder, o app envia trechos da conversa a provedores de linguagem. Antes de enviar, <b>removemos identificadores</b> (como CPF, telefone, e-mail e endereços) dos trechos. Isso reduz a exposição, mas <b>não garante anonimato</b>: um texto livre pode conter informações que identificam você.</p>
    <h2>Localização</h2>
    <p>Só com a sua permissão, para procurar UPA, UBS e CAPS num raio de 5 km. Não guardamos a sua localização.</p>
    <h2>Quando há risco</h2>
    <p>Se identificarmos sinais de risco, mostramos o CVV (188) e o SAMU (192). Em emergência, ligue 192.</p>
  </div>
</template>
<style scoped>
.texto { padding: 8px 24px 32px; overflow-y: auto; flex: 1; }
</style>
