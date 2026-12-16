<script setup lang="ts">
// Apoio: CVV 188 e SAMU 192 são links tel: que NÃO dependem de sessão nem de rede. A busca de unidades exige um turno com
// alerta (a spec): sem `?turno=` só mostramos os contatos. Coordenadas vivem só dentro da chamada e são descartadas.
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import * as auth from '@/api/auth'
import * as api from '@/api/endpoints'
import { ApiError, ehRedeError } from '@/api/erros'
import type { Unidade } from '@/api/tipos'
import Botao from '@/components/Botao.vue'
import Selo from '@/components/Selo.vue'

type Estado =
  | 'inicial' | 'sem-turno' | 'pedindo' | 'buscando' | 'encontrado' | 'parcial' | 'sem_resultados'
  | 'indisponivel' | 'sem-rede' | 'negada' | 'bloqueado' | 'limite'

const route = useRoute()
const turno = computed(() => (typeof route.query.turno === 'string' ? route.query.turno : ''))
const estado = ref<Estado>(turno.value ? 'inicial' : 'sem-turno')
const unidades = ref<Unidade[]>([])
const faltantes = ref<string[]>([])
const cvv = ref<HTMLAnchorElement | null>(null)
const usaCep = import.meta.env.VITE_FEATURE_APOIO_CEP === 'true'
const cep = ref('')
const cepAviso = ref(false)
const voltar = computed(() => (auth.autenticado() ? '/inicio' : '/login'))

const mapaGenerico = 'https://www.google.com/maps/search/?api=1&query=UPA+UBS+CAPS'
const linkMapa = (u: Unidade) => u.link_mapa || `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${u.nome} ${u.endereco}`)}`
const km = (m: number) => `${(m / 1000).toFixed(1).replace('.', ',')} km`

const grupos = computed(() => {
  const mapa = new Map<string, Unidade[]>()
  for (const u of [...unidades.value].sort((a, b) => a.distancia_metros - b.distancia_metros)) {
    mapa.set(u.categoria, [...(mapa.get(u.categoria) ?? []), u])
  }
  return [...mapa.entries()]
})

function posicao(): Promise<GeolocationPosition> {
  return new Promise((ok, falha) => {
    if (!navigator.geolocation) return falha(new Error('sem-geolocalizacao'))
    navigator.geolocation.getCurrentPosition(ok, falha, { timeout: 15_000, maximumAge: 60_000 })
  })
}

/** Pede a posição, faz UMA chamada e descarta as coordenadas (nada em estado, storage, log ou URL). */
async function buscar() {
  estado.value = 'buscando'
  try {
    const p = await posicao()
    const r = await api.apoioProximo(turno.value, p.coords.latitude, p.coords.longitude)
    unidades.value = r.unidades ?? []
    faltantes.value = r.categorias_indisponiveis ?? []
    estado.value = ({ encontrado: 'encontrado', parcial: 'parcial', sem_resultados: 'sem_resultados', indisponivel: 'indisponivel' } as const)[r.estado]
  } catch (e) {
    if (e instanceof GeolocationPositionError || (e instanceof Error && e.message === 'sem-geolocalizacao')) estado.value = 'negada'
    else if (ehRedeError(e)) estado.value = 'sem-rede'
    else if (e instanceof ApiError && (e.status === 404 || e.status === 409)) estado.value = 'bloqueado'
    else if (e instanceof ApiError && e.status === 429) estado.value = 'limite'
    else estado.value = 'indisponivel'
  }
}

onMounted(() => cvv.value?.focus())
</script>

<template>
  <div class="apoio">
    <h1>Você não está sozinho(a).</h1>
    <p class="texto-suave">Fale com alguém agora. Escolha uma opção:</p>

    <a ref="cvv" class="ligar cvv" href="tel:188">
      <span><strong>Ligar para o CVV</strong><small>Conversa de apoio emocional</small></span><b>188</b>
    </a>
    <a class="ligar samu" href="tel:192">
      <span><strong>Ligar para o SAMU</strong><small>Emergência médica</small></span><b>192</b>
    </a>

    <section class="pilha" aria-live="polite">
      <!-- Sem turno de alerta: só os contatos (decisão de produto a confirmar: L-05). -->
      <div v-if="estado === 'sem-turno'" class="cartao suave pilha">
        <h2>Os botões acima funcionam sempre</h2>
        <p class="texto-suave">A busca de UPA, UBS e CAPS perto de você só é oferecida quando você chega aqui por um alerta durante o check-in. <Selo tipo="decidir" /></p>
      </div>

      <div v-else-if="estado === 'inicial' || estado === 'pedindo'" class="cartao pilha">
        <h2>Quer ver unidades perto de você?</h2>
        <p class="texto-suave">Posso procurar UPA, UBS e CAPS em até 5 km. Preciso da sua localização só para essa busca, e não guardo essa informação.</p>
        <Botao @click="buscar">Permitir localização</Botao>
        <RouterLink :to="voltar" class="link-botao centro">Agora não</RouterLink>
      </div>

      <p v-else-if="estado === 'buscando'" class="cartao suave" role="status">Procurando unidades perto de você…</p>

      <template v-else-if="estado === 'encontrado' || estado === 'parcial'">
        <h2 class="titulo-secao">Unidades de apoio perto de você</h2>
        <div v-for="[cat, lista] in grupos" :key="cat" class="pilha">
          <ul class="lista-limpa">
            <li v-for="u in lista" :key="u.id" class="cartao unidade">
              <div class="info">
                <span class="chip cat">{{ cat }}</span>
                <strong>{{ u.nome }}</strong>
                <span class="texto-peq texto-suave">{{ u.endereco }}</span>
                <span class="texto-peq">{{ km(u.distancia_metros) }}</span>
              </div>
              <a class="mapa" :href="linkMapa(u)" target="_blank" rel="noopener">Abrir no mapa</a>
            </li>
          </ul>
        </div>
        <div v-if="estado === 'parcial'" class="cartao pessego pilha" role="status">
          <strong>Não consegui buscar {{ faltantes.join(', ') || 'uma categoria' }} agora.</strong>
          <p class="texto-peq">Os outros resultados estão acima.</p>
          <Botao variante="secundario" :bloco="false" @click="buscar">Tentar de novo</Botao>
        </div>
        <p class="texto-peq texto-suave centro">Confirme o horário de atendimento antes de ir.</p>
      </template>

      <div v-else-if="estado === 'sem_resultados'" class="cartao pilha">
        <h2>Nenhuma unidade em 5 km</h2>
        <p class="texto-suave">Não achei UPA, UBS ou CAPS por perto. Os contatos de apoio continuam funcionando.</p>
        <a class="mapa grande" :href="mapaGenerico" target="_blank" rel="noopener">Procurar no mapa</a>
      </div>

      <div v-else-if="estado === 'sem-rede'" class="cartao pessego pilha" role="status">
        <h2>Sem internet agora</h2>
        <p>Não consegui buscar os pontos de apoio. Os botões de ligar continuam funcionando.</p>
        <Botao variante="secundario" @click="buscar">Tentar de novo</Botao>
      </div>

      <div v-else-if="estado === 'indisponivel' || estado === 'limite' || estado === 'bloqueado'" class="cartao pessego pilha" role="status">
        <h2>{{ estado === 'limite' ? 'Muitas buscas em pouco tempo' : estado === 'bloqueado' ? 'Não consegui liberar a busca' : 'A busca não está disponível agora' }}</h2>
        <p>
          {{ estado === 'limite' ? 'Aguarde um pouco e tente de novo.' : estado === 'bloqueado' ? 'Esta busca só vale para o alerta mais recente da conversa ativa.' : 'Não consegui buscar os pontos de apoio.' }}
          Os botões de ligar continuam funcionando.
        </p>
        <Botao v-if="estado !== 'bloqueado'" variante="secundario" @click="buscar">Tentar de novo</Botao>
      </div>

      <div v-else-if="estado === 'negada'" class="cartao pilha">
        <h2>Sem localização, sem problema</h2>
        <p class="texto-suave">Os contatos acima continuam valendo. Você também pode procurar no mapa.</p>
        <a class="mapa grande" :href="mapaGenerico" target="_blank" rel="noopener">Procurar no mapa</a>
        <template v-if="usaCep">
          <label class="rotulo-campo" for="cep">Cidade ou CEP <Selo tipo="decidir" /></label>
          <input id="cep" v-model="cep" class="campo" autocomplete="postal-code" />
          <Botao variante="secundario" @click="cepAviso = true">Buscar pontos de apoio</Botao>
          <p v-if="cepAviso" class="aviso-caixa" role="status">A busca por cidade ou CEP não existe na API (o contrato recebe só coordenadas). Decisão de produto pendente.</p>
        </template>
      </div>
    </section>

    <RouterLink :to="voltar" class="link-botao centro volta">Voltar ao início</RouterLink>
  </div>
</template>

<style scoped>
.apoio { flex: 1; overflow-y: auto; padding: 28px 22px 24px; display: flex; flex-direction: column; gap: 14px; }
.ligar { display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 68px; padding: 12px 20px; border-radius: 22px; text-decoration: none; color: #fff; }
.ligar span { display: flex; flex-direction: column; }
.ligar small { opacity: 0.92; }
.ligar b { font-size: 1.75rem; }
.cvv { background: var(--cor-primaria); }
.samu { background: var(--cor-terracota); }
.unidade { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.info { display: flex; flex-direction: column; gap: 2px; align-items: flex-start; }
.mapa { flex: none; display: inline-flex; align-items: center; justify-content: center; min-height: var(--alvo-min); padding: 8px 16px; border-radius: 999px; background: var(--cor-primaria); color: #fff; font-weight: 800; font-size: var(--fs-peq); text-decoration: none; }
.mapa.grande { min-height: 52px; font-size: var(--fs-corpo); }
.volta { margin-top: auto; }
</style>
