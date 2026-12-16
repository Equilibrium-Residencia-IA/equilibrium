<script setup lang="ts">
// Painel de desenvolvedor: fechado por padrão. Fora do frame do celular, para ver app e requisições lado a lado.
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import * as auth from '@/api/auth'
import { chamar, ultimaIdempotente } from '@/api/http'
import { useSessao } from '@/stores/sessao'
import { registro, semSegredos, type MetaRequest } from './registro'

const router = useRouter()
const sessao = useSessao()
const escolhida = ref<MetaRequest | null>(null)
const resultadoReenvio = ref('')
const segundos = ref<number | null>(null)
let rel: number | undefined

const SIMULADORES: { nome: string; rotulo: string; dica: string }[] = [
  { nome: 'triagem_alerta', rotulo: 'Triagem em alerta', dica: 'O turno termina em interrompido_por_risco' },
  { nome: 'triagem_indisponivel', rotulo: 'Triagem indisponível', dica: 'Turno termina em triagem_indisponivel' },
  { nome: 'classificacao_indisponivel', rotulo: 'JEV emocional indisponível', dica: 'Momento salvo sem classificação' },
  { nome: 'falha_apos_gravacao', rotulo: 'Falha técnica pós-gravação (503)', dica: 'turno_falhou com efeitos confirmados' },
  { nome: 'places_parcial', rotulo: 'Places parcial', dica: 'Uma categoria indisponível' },
  { nome: 'places_sem_resultados', rotulo: 'Places sem resultados', dica: 'Nenhuma unidade em 5 km' },
  { nome: 'places_indisponivel', rotulo: 'Places indisponível', dica: 'Integração fora do ar' },
  { nome: 'broker_lento', rotulo: 'Broker lento', dica: 'Relatório fica pendente por ~30 s' },
]
const TIMEZONES = ['America/Sao_Paulo', 'America/Manaus', 'America/Noronha', 'UTC', 'Europe/Lisbon', 'Pacific/Auckland']

const alternar = (nome: string) => {
  const i = registro.simulacoes.indexOf(nome)
  if (i >= 0) registro.simulacoes.splice(i, 1)
  else registro.simulacoes.push(nome)
}
const trocarConta = async (conta: string) => {
  await sessao.entrarDev(conta)
  await router.replace('/inicio')
}
const reenviar = async () => {
  if (!ultimaIdempotente) return
  const antes = registro.ultimo
  const { metodo, caminho, opcoes } = ultimaIdempotente
  try {
    const dados = await chamar<unknown>(metodo, caminho, opcoes)
    resultadoReenvio.value = `Mesma chave reenviada: ${registro.ultimo?.status}. ${JSON.stringify(semSegredos(dados)) === JSON.stringify(antes?.corpo) ? 'Corpo IDÊNTICO ao original (idempotente).' : 'Corpo diferente do original.'}`
  } catch (e) {
    resultadoReenvio.value = `Reenvio falhou: ${(e as Error).message}`
  }
}
const expirar = () => { registro.renovarSozinho = false; auth.expirarAgora() }
const copiar = (t: string) => navigator.clipboard?.writeText(t)
const json = computed(() => (escolhida.value ?? registro.ultimo ? JSON.stringify((escolhida.value ?? registro.ultimo)?.corpo, null, 2) : ''))

onMounted(() => { rel = window.setInterval(() => (segundos.value = auth.segundosParaExpirar()), 1000) })
onBeforeUnmount(() => clearInterval(rel))
</script>

<template>
  <button class="fab" type="button" aria-label="Abrir painel de desenvolvedor" :aria-expanded="registro.aberto" @click="registro.aberto = !registro.aberto">
    DEV
  </button>
  <aside v-if="registro.aberto" class="drawer" aria-label="Painel de desenvolvedor">
    <header class="topo">
      <strong>Painel de desenvolvedor</strong>
      <button type="button" class="fechar" aria-label="Fechar painel" @click="registro.aberto = false">×</button>
    </header>

    <section>
      <h3>Conta de seed (isolamento, REQ-05)</h3>
      <p class="peq">Atual: <b>{{ sessao.conta ?? 'sem sessão' }}</b>
        <template v-if="segundos !== null"> · token expira em {{ segundos > 0 ? segundos + ' s' : 'expirado' }}</template></p>
      <div class="linha">
        <button v-for="c in auth.CONTAS_SEED" :key="c" type="button" class="b" :class="{ on: sessao.conta === c }" @click="trocarConta(c)">{{ c }}</button>
      </div>
      <label class="chk"><input v-model="registro.renovarSozinho" type="checkbox" /> Renovar token de DEV sozinho num 401</label>
      <button type="button" class="b" @click="expirar">Expirar sessão agora (testar 401 → login)</button>
    </section>

    <section>
      <h3>Último request</h3>
      <template v-if="registro.ultimo">
        <dl class="kv">
          <dt>Rota</dt><dd>{{ registro.ultimo.metodo }} {{ registro.ultimo.caminho }}</dd>
          <dt>Status</dt><dd>{{ registro.ultimo.status }} · {{ registro.ultimo.ms }} ms</dd>
          <dt>request_id</dt><dd>{{ registro.ultimo.requestId }} <button type="button" class="mini" @click="copiar(registro.ultimo.requestId)">copiar</button></dd>
          <dt>trace_id</dt><dd>{{ registro.ultimo.traceId || '(a API não devolveu: só no modo local)' }}</dd>
          <dt>manifest_hash</dt><dd>{{ registro.ultimo.manifestHash ? registro.ultimo.manifestHash.slice(0, 16) + '…' : '(idem)' }}</dd>
          <dt>Idempotency-Key</dt><dd>{{ registro.ultimo.chave || '(sem)' }}</dd>
          <dt>Simulando</dt><dd>{{ registro.ultimo.simulando.join(', ') || '(nada)' }}</dd>
        </dl>
        <details><summary>Corpo da resposta (sem tokens)</summary><pre>{{ json }}</pre></details>
      </template>
      <p v-else class="peq">Nenhuma chamada ainda.</p>
      <details v-if="registro.historico.length > 1">
        <summary>Histórico ({{ registro.historico.length }})</summary>
        <ul class="hist">
          <li v-for="(h, i) in registro.historico" :key="i"><button type="button" class="mini" @click="escolhida = h">{{ h.metodo }} {{ h.caminho }} → {{ h.status }}</button></li>
        </ul>
      </details>
      <button type="button" class="b" :disabled="!ultimaIdempotente" @click="reenviar">Reenviar a última chamada com a MESMA chave (REQ-02)</button>
      <p v-if="resultadoReenvio" class="peq" role="status">{{ resultadoReenvio }}</p>
      <a class="peq" href="http://localhost:5000" target="_blank" rel="noopener">Trace no MLflow local (só com o perfil observability ativo)</a>
    </section>

    <section>
      <h3>Simuladores de falha</h3>
      <p class="peq">{{ registro.modoLocal ? 'Enviados no cabeçalho X-Debug-Simulate em toda requisição, enquanto armados.' : 'A API não está em modo local: os ganchos não existem (fail-closed).' }}</p>
      <label v-for="s in SIMULADORES" :key="s.nome" class="chk" :title="s.dica">
        <input type="checkbox" :checked="registro.simulacoes.includes(s.nome)" :disabled="!registro.modoLocal" @change="alternar(s.nome)" />
        {{ s.rotulo }}
      </label>
    </section>

    <section>
      <h3>Rede e relógio do cliente</h3>
      <label class="chk"><input v-model="registro.forcarOffline" type="checkbox" /> Forçar «sem internet»</label>
      <label class="chk"><input v-model="registro.relogio.ativo" type="checkbox" /> Simular data, hora e fuso</label>
      <div v-if="registro.relogio.ativo" class="grade">
        <input v-model="registro.relogio.data" type="date" aria-label="Data simulada" />
        <input v-model="registro.relogio.hora" type="time" aria-label="Hora simulada" />
        <select v-model="registro.relogio.fuso" aria-label="Fuso IANA simulado"><option v-for="z in TIMEZONES" :key="z">{{ z }}</option></select>
      </div>
      <p class="peq">Afeta só o cliente (períodos do relatório, «hoje»). O servidor resolve «ontem» pelo fuso da conta e pelo relógio dele (lacuna L-04).</p>
    </section>
  </aside>
</template>

<style scoped>
.fab { position: fixed; right: 14px; bottom: 14px; z-index: 100; min-width: 52px; min-height: 52px; border-radius: 50%; border: 2px solid #fff; background: #3b3b3b; color: #fff; font-weight: 800; font-size: 0.75rem; box-shadow: 0 4px 14px rgb(0 0 0 / 35%); }
.drawer { position: fixed; top: 0; right: 0; bottom: 0; width: min(430px, 100vw); z-index: 99; background: #1f2421; color: #e9efe9; overflow-y: auto; padding: 14px 16px 90px; font-size: 0.8125rem; box-shadow: -8px 0 30px rgb(0 0 0 / 40%); }
.topo { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
.fechar { background: none; border: 0; color: #fff; font-size: 1.6rem; min-width: 40px; min-height: 40px; }
section { border-top: 1px solid #3a423d; padding: 12px 0; display: flex; flex-direction: column; gap: 8px; }
h3 { font-size: 0.8125rem; color: #ffd98a; text-transform: uppercase; letter-spacing: 0.05em; margin: 0; }
.peq { font-size: 0.75rem; color: #b9c4bc; margin: 0; }
.linha { display: flex; gap: 8px; }
.b { background: #2f3733; color: #fff; border: 1px solid #55615a; border-radius: 10px; padding: 8px 12px; min-height: 40px; text-align: left; }
.b.on { background: #2f6b4f; border-color: #6fcf9d; }
.b:disabled { opacity: 0.5; }
.mini { background: #2f3733; color: #fff; border: 1px solid #55615a; border-radius: 8px; padding: 2px 8px; font-size: 0.72rem; }
.chk { display: flex; align-items: center; gap: 8px; min-height: 32px; }
.chk input { width: 18px; height: 18px; }
.kv { display: grid; grid-template-columns: 110px 1fr; gap: 3px 8px; margin: 0; word-break: break-all; }
.kv dt { color: #9fb0a4; }
.kv dd { margin: 0; }
pre { background: #131715; padding: 8px; border-radius: 8px; overflow: auto; max-height: 220px; font-size: 0.72rem; }
.grade { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.grade select { grid-column: 1 / -1; }
.grade input, .grade select { background: #2f3733; color: #fff; border: 1px solid #55615a; border-radius: 8px; padding: 6px; min-height: 36px; }
.hist { list-style: none; margin: 6px 0 0; padding: 0; display: flex; flex-direction: column; gap: 4px; }
a { color: #8cc7ff; }
</style>
