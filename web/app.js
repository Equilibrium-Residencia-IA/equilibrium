/* Protótipo web do Equilibrium sobre a API /v1 real. Sem build e sem dependências.
   Todo texto vindo da API passa por esc() antes de entrar no HTML. */
"use strict";

const $tela = document.getElementById("tela");
const $modal = document.getElementById("modal");

const estado = {
  conta: sessionStorage.getItem("conta"),
  token: sessionStorage.getItem("token"),
  conversa: null,
  turnoRisco: null,       // último turno interrompido por risco na conversa atual
  onboarding: null,       // resposta de GET /v1/perfil/onboarding
};
const local = {
  get: (k) => localStorage.getItem(`${k}:${estado.conta}`),
  set: (k, v) => localStorage.setItem(`${k}:${estado.conta}`, v),
};

/* ---------- utilidades ---------- */
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`);
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const dataCurta = (iso) => { if (!iso) return "sem data"; const [a, m, d] = iso.slice(0, 10).split("-"); return `${+d} ${MESES[+m - 1]} ${a}`; };
const dataDM = (iso) => { if (!iso) return ""; const [, m, d] = iso.slice(0, 10).split("-"); return `${d}/${m}`; };
const isoLocal = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const diasAtras = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return isoLocal(d); };
const km = (m) => `${(m / 1000).toFixed(1).replace(".", ",")} km`;
const $ = (sel) => $modal.querySelector(sel) || $tela.querySelector(sel);

const CATEGORIAS = { trabalho_estudos: "Trabalho e estudos", relacoes: "Relações", corpo_saude: "Corpo e saúde", rotina_lazer: "Rotina e lazer", outro: "Outro" };
const EMOCOES = {
  joy: "alegria", sadness: "tristeza", fear: "medo", anger: "raiva", trust: "confiança", disgust: "aversão",
  surprise: "surpresa", anticipation: "expectativa", neutral: "neutro", admiration: "admiração", amusement: "diversão",
  annoyance: "irritação", approval: "aprovação", caring: "cuidado", confusion: "confusão", curiosity: "curiosidade",
  desire: "desejo", disappointment: "decepção", disapproval: "desaprovação", embarrassment: "vergonha",
  excitement: "empolgação", gratitude: "gratidão", grief: "luto", love: "amor", nervousness: "nervosismo",
  optimism: "otimismo", pride: "orgulho", realization: "percepção", relief: "alívio", remorse: "remorso",
};
const ORIGENS = { onboarding: "Anamnese", chat: "Conversa", edicao_direta: "Você escreveu" };
const CLASSIFICACAO = { classificada: "Emoções identificadas automaticamente", sem_rotulo: "Nenhuma emoção identificada", indisponivel: "Classificação indisponível" };
const SIGLAS = { upa: "UPA", ubs: "UBS", caps: "CAPS" };
const emocao = (r) => EMOCOES[r] || r;

/* ---------- ícones ---------- */
const I = {
  voltar: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 5l-7 7 7 7"/></svg>',
  enviar: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
  telefone: '<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><path d="M6.6 10.8a15.2 15.2 0 006.6 6.6l2.2-2.2a1 1 0 011-.25 11.4 11.4 0 003.6.57 1 1 0 011 1V20a1 1 0 01-1 1A17 17 0 013 4a1 1 0 011-1h3.5a1 1 0 011 1c0 1.25.2 2.45.57 3.6a1 1 0 01-.25 1z"/></svg>',
  pino: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 21s-7-6.2-7-11.5A7 7 0 0119 9.5C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/></svg>',
  semRede: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 3l18 18M8.5 16.5a5 5 0 017 0M5 12.5a10 10 0 015.5-2.8M19 12.5a10 10 0 00-2.2-1.6M2 8.8a15 15 0 015-2.8M22 8.8A15 15 0 0012 5"/><circle cx="12" cy="20" r="1" fill="currentColor"/></svg>',
  ok: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  seta: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 5l7 7-7 7"/></svg>',
};

/* O panda da equipe: rosto para avatar, corpo inteiro acenando nas telas de boas-vindas. */
function panda(tamanho = 150, { corpo = true, classe = "centro" } = {}) {
  if (!corpo) {
    return `<svg class="panda avatar ${classe}" width="${tamanho}" height="${tamanho}" viewBox="0 0 64 64" aria-hidden="true">
      <circle cx="14" cy="14" r="9" fill="#1F2523"/><circle cx="50" cy="14" r="9" fill="#1F2523"/>
      <circle cx="32" cy="34" r="25" fill="#fff" stroke="#1F2523" stroke-width="2.5"/>
      <ellipse cx="22" cy="32" rx="7" ry="8.5" fill="#1F2523" transform="rotate(-20 22 32)"/>
      <ellipse cx="42" cy="32" rx="7" ry="8.5" fill="#1F2523" transform="rotate(20 42 32)"/>
      <circle cx="23" cy="31" r="2.6" fill="#fff"/><circle cx="41" cy="31" r="2.6" fill="#fff"/>
      <ellipse cx="32" cy="42" rx="3.6" ry="2.6" fill="#1F2523"/>
      <circle cx="16" cy="44" r="3.5" fill="#F4B9AE"/><circle cx="48" cy="44" r="3.5" fill="#F4B9AE"/>
    </svg>`;
  }
  return `<svg class="panda ${classe}" width="${tamanho}" height="${Math.round(tamanho * 1.15)}" viewBox="0 0 160 184" aria-hidden="true">
    <ellipse cx="80" cy="176" rx="46" ry="6" fill="#1E3A33" opacity=".08"/>
    <path d="M40 120c0-22 18-36 40-36s40 14 40 36v32c0 12-10 20-22 20H62c-12 0-22-8-22-20z" fill="#fff" stroke="#1F2523" stroke-width="3"/>
    <path d="M44 112c-14 4-20 16-16 26 3 7 11 8 16 3z" fill="#1F2523"/>
    <path d="M116 108c8-14 14-30 22-36 6-4 13 1 11 8-3 12-12 26-20 36z" fill="#1F2523"/>
    <ellipse cx="62" cy="170" rx="14" ry="9" fill="#1F2523"/><ellipse cx="98" cy="170" rx="14" ry="9" fill="#1F2523"/>
    <circle cx="38" cy="26" r="17" fill="#1F2523"/><circle cx="122" cy="26" r="17" fill="#1F2523"/>
    <ellipse cx="80" cy="64" rx="52" ry="46" fill="#fff" stroke="#1F2523" stroke-width="3"/>
    <ellipse cx="60" cy="60" rx="13" ry="16" fill="#1F2523" transform="rotate(-22 60 60)"/>
    <ellipse cx="100" cy="60" rx="13" ry="16" fill="#1F2523" transform="rotate(22 100 60)"/>
    <circle cx="62" cy="58" r="5" fill="#fff"/><circle cx="98" cy="58" r="5" fill="#fff"/>
    <ellipse cx="80" cy="78" rx="7" ry="5" fill="#1F2523"/>
    <path d="M73 87q7 6 14 0" fill="none" stroke="#1F2523" stroke-width="2.6" stroke-linecap="round"/>
    <circle cx="44" cy="82" r="8" fill="#F4B9AE"/><circle cx="116" cy="82" r="8" fill="#F4B9AE"/>
  </svg>`;
}

const topo = (titulo, voltar = "inicio", fim = "") =>
  `<header class="topo"><button class="icone-btn" data-ir="${voltar}" aria-label="Voltar">${I.voltar}</button><h1>${esc(titulo)}</h1><div class="fim">${fim}</div></header>`;
const botaoSocorro = `<button class="socorro" data-ir="apoio">${I.telefone} Preciso de ajuda agora</button>`;
const carregando = (texto = "Carregando…") => `<div class="carregando"><span class="giro"></span>${texto}</div>`;

/* ---------- API ---------- */
class ErroApi extends Error {
  constructor(status, corpo) {
    const detalhe = Array.isArray(corpo?.detail) ? "Dados inválidos." : corpo?.detail;
    super(corpo?.mensagem || detalhe || `Erro ${status} no servidor.`);
    this.status = status; this.corpo = corpo;
  }
}
const mensagemDe = (e) => (e instanceof ErroApi ? e.message : "Sem conexão com o servidor. Ele está rodando?");

async function pedirToken(conta) {
  const r = await fetch("/dev/token", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ conta }) });
  const corpo = await r.json().catch(() => ({}));
  if (!r.ok) throw new ErroApi(r.status, corpo);
  estado.conta = conta; estado.token = corpo.token;
  sessionStorage.setItem("conta", conta); sessionStorage.setItem("token", corpo.token);
}

async function api(metodo, caminho, corpo, cabecalhos = {}, renovou = false) {
  const r = await fetch(caminho, {
    method: metodo,
    headers: { Authorization: `Bearer ${estado.token}`, ...(corpo !== undefined ? { "Content-Type": "application/json" } : {}), ...cabecalhos },
    body: corpo !== undefined ? JSON.stringify(corpo) : undefined,
  });
  if (r.status === 401 && !renovou && estado.conta) { // o token dura 15 min: renova e tenta uma vez
    await pedirToken(estado.conta);
    return api(metodo, caminho, corpo, cabecalhos, true);
  }
  if (r.status === 204) return null;
  const dados = await r.json().catch(() => ({}));
  if (!r.ok) throw new ErroApi(r.status, dados);
  return dados;
}

/* ---------- navegação ---------- */
function render(html, classe = "") { $tela.className = `tela ${classe}`; $tela.innerHTML = html; $tela.scrollTop = 0; }
function abrirModal(html) { $modal.innerHTML = `<div class="folha" role="dialog" aria-modal="true">${html}</div>`; $modal.hidden = false; $modal.querySelector("textarea, input, button")?.focus(); }
function fecharModal() { $modal.hidden = true; $modal.innerHTML = ""; }
$modal.addEventListener("click", (e) => { if (e.target === $modal || e.target.closest("[data-fechar]")) fecharModal(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$modal.hidden) fecharModal(); });
document.addEventListener("click", (e) => {
  const alvo = e.target.closest("[data-ir]");
  if (alvo) { e.preventDefault(); fecharModal(); ir(alvo.dataset.ir); }
});

const TELAS = {};
function ir(nome, ...args) {
  if (!estado.token && nome !== "login") nome = "login";
  TELAS[nome](...args);
}
const nomePreferido = () => {
  const item = estado.onboarding?.respostas?.nome;
  return item && item.estado === "ativo" && typeof item.valor === "string" ? item.valor : "";
};
const respondeuAnamnese = () => Object.keys(estado.onboarding?.respostas || {}).length > 0 || local.get("anamnese") === "feita";

/* Depois do login decide o caminho: primeiro acesso → termos → anamnese → início. */
async function entrarNoApp() {
  try { estado.onboarding = await api("GET", "/v1/perfil/onboarding"); } catch { estado.onboarding = null; }
  if (!local.get("termos")) return ir("primeiroAcesso");
  if (estado.onboarding?.versao_formulario && !respondeuAnamnese()) return ir("anamnese");
  return ir("inicio");
}

/* ---------- login ---------- */
TELAS.login = () => {
  render(`<div class="pilha">
      ${panda(92, { corpo: false })}
      <p class="marca">Equilibrium</p>
      <p class="subtitulo">Entre para continuar de onde parou.</p>
      <label class="rotulo" for="conta">Conta de desenvolvimento</label>
      <select id="conta" class="campo"><option value="dev-1">dev-1</option><option value="dev-2">dev-2</option></select>
      <p class="nota-proto" style="margin-top:10px">O backend ainda não tem login. O protótipo entra com as contas criadas por semear.py.</p>
    </div>
    <div class="empurra"><button class="btn" id="entrar">Entrar</button><p class="erro" id="erro"></p></div>`, "centro");
  $("#entrar").onclick = async () => {
    $("#erro").textContent = "";
    try { await pedirToken($("#conta").value); await entrarNoApp(); }
    catch (e) { $("#erro").textContent = mensagemDe(e); }
  };
};

/* ---------- primeiro acesso e termos ---------- */
TELAS.primeiroAcesso = () => {
  render(`<div class="pilha">
      <div class="balao">Oi! Que bom ter você aqui.</div>
      ${panda(150)}
      <p class="subtitulo" style="margin-top:18px">Antes do primeiro check-in, vou fazer algumas perguntas rápidas para te conhecer melhor.</p>
    </div>
    <div class="empurra"><button class="btn" data-ir="termos">Começar agora</button><p class="mini">Uma pergunta por vez, no seu ritmo.</p>${botaoSocorro}</div>`, "centro");
};

TELAS.termos = () => {
  render(`<div class="cena" style="align-items:center;margin-top:8px">${panda(48, { corpo: false, classe: "" })}
      <div><h2 class="titulo" style="margin:0">Antes de começar</h2><p class="subtitulo" style="margin:0">Leia e aceite para continuar</p></div></div>
    <div class="resumo-termos">
      <strong style="font-size:13px;color:var(--pinho)">Resumo dos termos</strong>
      <ul>
        <li>Não fazemos diagnóstico e não substituímos um profissional de saúde.</li>
        <li>Suas conversas são dados sensíveis de saúde. Só usamos com o seu consentimento, e você pode apagar quando quiser.</li>
        <li>Se houver sinais de risco, mostramos CVV 188, SAMU 192 e serviços de apoio perto de você. A localização só é pedida nessa hora.</li>
      </ul>
      <button class="link" id="ler" style="padding:0">Ler os termos completos</button>
    </div>
    <label class="aceite"><input type="checkbox" id="t1"> Li e aceito os Termos de Uso.</label>
    <label class="aceite"><input type="checkbox" id="t2"> Autorizo o uso dos meus dados de saúde e bem-estar para o funcionamento do app, como descrito nos termos.</label>
    <div class="empurra"><button class="btn" id="aceitar" disabled>Aceitar e continuar</button>
      <p class="mini" style="text-align:center;margin:0">Sem o aceite não é possível usar o Equilibrium. <button class="link" id="sair" style="padding:0">Sair</button></p></div>`);
  const atualizar = () => { $("#aceitar").disabled = !($("#t1").checked && $("#t2").checked); };
  $("#t1").onchange = atualizar; $("#t2").onchange = atualizar;
  $("#aceitar").onclick = () => {
    local.set("termos", new Date().toISOString());
    ir(estado.onboarding?.versao_formulario && !respondeuAnamnese() ? "anamnese" : "inicio");
  };
  $("#sair").onclick = sair;
  $("#ler").onclick = () => abrirModal(`<h3>Termos de Uso</h3>
    <p>O texto completo está no documento "Termos de Uso do Equilibrium". Os pontos principais: o app não é serviço de saúde nem de emergência; relatos emocionais são dados sensíveis tratados com o seu consentimento (LGPD, art. 11); Groq, JEV e Google Places recebem só o necessário; você pode editar e apagar o que foi salvo.</p>
    <button class="btn" data-fechar>Entendi</button>`);
};

/* ---------- anamnese (primeiro check-in) ---------- */
const PERGUNTAS = {
  nome: "Como você prefere ser chamado(a)?",
  sono: "Como tem sido seu sono nas últimas semanas?",
  energia: "E a sua energia durante o dia?",
  peso: "O que tem pesado mais ultimamente?",
  objetivo: "O que você espera do Equilibrium?",
  tempo: "Quanto tempo você quer dedicar a cada check-in?",
};
TELAS.anamnese = (indice = 0, respostas = {}) => {
  const campos = estado.onboarding?.campos || [];
  if (!campos.length) return ir("inicio");
  const campo = campos[indice];
  const regras = campo.regras || {};
  const atual = respostas[campo.campo_id];
  const pergunta = PERGUNTAS[campo.campo_id] || campo.chave_semantica.replace(/_/g, " ");
  const ultimo = indice === campos.length - 1;
  const multipla = campo.tipo === "multipla";

  let corpo;
  if (campo.tipo === "texto") {
    corpo = `<input class="campo" id="texto" maxlength="${regras.max_caracteres || 200}" placeholder="Escreva aqui" value="${esc(atual || "")}">`;
  } else {
    const opcoes = campo.tipo === "booleano" ? [["Sim", "true"], ["Não", "false"]] : (regras.opcoes || []).map((o) => [o, o]);
    const marcado = (v) => (multipla ? (atual || []).includes(v) : String(atual) === v);
    corpo = `<div class="opcoes">${opcoes.map(([rotulo, v]) => `<button class="opcao ${multipla ? "multipla" : ""}" data-valor="${esc(v)}" aria-pressed="${marcado(v)}">${esc(rotulo)}<span class="marca-opcao">${marcado(v) ? I.ok : ""}</span></button>`).join("")}</div>
      ${multipla ? '<p class="mini" style="margin:8px 0 0">Pode escolher mais de uma.</p>' : ""}`;
  }

  render(`<header class="topo" style="grid-template-columns:40px 1fr 40px">
      <button class="icone-btn" id="voltar" aria-label="Voltar">${I.voltar}</button>
      <div class="progresso" role="progressbar" aria-label="Progresso" aria-valuenow="${indice + 1}" aria-valuemin="1" aria-valuemax="${campos.length}"><i style="width:${((indice + 1) / campos.length) * 100}%"></i></div><span></span></header>
    <div class="cena">${panda(56, { corpo: false, classe: "" })}<div class="balao lateral">${esc(pergunta)}</div></div>
    ${corpo}
    ${!regras.obrigatorio ? '<button class="link" id="pular" style="margin-top:10px">Prefiro não responder</button>' : ""}
    <div class="empurra"><button class="btn" id="continuar">${ultimo ? "Concluir" : "Continuar"}</button><p class="erro" id="erro"></p></div>`);

  const valor = () => (campo.tipo === "texto" ? $("#texto").value.trim() : respostas[campo.campo_id]);
  const podeSeguir = () => { const v = valor(); $("#continuar").disabled = v === undefined || v === "" || (Array.isArray(v) && !v.length); };
  $tela.querySelectorAll(".opcao").forEach((b) => b.addEventListener("click", () => {
    const v = campo.tipo === "booleano" ? b.dataset.valor === "true" : b.dataset.valor;
    if (multipla) {
      const lista = new Set(respostas[campo.campo_id] || []);
      if (lista.has(v)) lista.delete(v); else lista.add(v);
      respostas[campo.campo_id] = [...lista];
    } else respostas[campo.campo_id] = v;
    TELAS.anamnese(indice, respostas);
  }));
  const $texto = $tela.querySelector("#texto");
  if ($texto) {
    $texto.addEventListener("input", podeSeguir);
    $texto.addEventListener("keydown", (e) => { if (e.key === "Enter" && !$("#continuar").disabled) $("#continuar").click(); });
    $texto.focus();
  }
  podeSeguir();

  $("#voltar").onclick = () => (indice === 0 ? ir("termos") : TELAS.anamnese(indice - 1, respostas));
  const $pular = $tela.querySelector("#pular");
  if ($pular) $pular.onclick = () => { delete respostas[campo.campo_id]; avancar(); };
  $("#continuar").onclick = () => { respostas[campo.campo_id] = valor(); avancar(); };

  async function avancar() {
    if (!ultimo) return TELAS.anamnese(indice + 1, respostas);
    const existentes = estado.onboarding.respostas || {};
    const lote = {};
    Object.entries(respostas).forEach(([id, v]) => {
      if (v === undefined || v === "" || (Array.isArray(v) && !v.length)) return;
      lote[id] = { valor: v, revisao_esperada: existentes[id]?.revisao ?? null };
    });
    $("#continuar").disabled = true;
    try {
      if (Object.keys(lote).length) estado.onboarding = await api("PUT", "/v1/perfil/onboarding", { versao_formulario: estado.onboarding.versao_formulario, respostas: lote });
      local.set("anamnese", "feita");
      TELAS.anamneseFim();
    } catch (e) {
      $("#continuar").disabled = false;
      $("#erro").textContent = e.corpo?.campos ? Object.values(e.corpo.campos).join(" · ") : mensagemDe(e);
    }
  }
};
TELAS.anamneseFim = () => {
  const nome = nomePreferido();
  render(`<div class="pilha">
      <div class="balao">Obrigado${nome ? `, ${esc(nome)}` : ""}!<small>Guardei suas respostas nas Memórias.</small></div>
      ${panda(150)}
      <p class="subtitulo" style="margin-top:18px">Você pode revisar ou apagar essas respostas quando quiser.</p>
    </div>
    <div class="empurra"><button class="btn" data-ir="checkin">Fazer meu primeiro check-in</button><button class="btn contorno" data-ir="inicio">Ir para o início</button></div>`, "centro");
};

/* ---------- início ---------- */
function sair() { sessionStorage.clear(); estado.token = estado.conta = null; estado.onboarding = null; estado.turnoRisco = null; ir("login"); }
TELAS.inicio = () => {
  const nome = nomePreferido();
  render(`<div style="display:flex;justify-content:flex-end"><button class="link" id="sair">Sair</button></div>
    <div class="pilha">
      <div class="balao">Bem-vindo(a) de volta${nome ? `,<br>${esc(nome)}` : ""}!</div>
      ${panda(160)}
    </div>
    <div class="empurra">
      <button class="btn" data-ir="checkin">Fazer meu check-in</button>
      <div class="dupla"><button class="btn contorno" data-ir="momentos">Momentos</button><button class="btn contorno" data-ir="memorias">Memórias</button></div>
      <button class="btn contorno" data-ir="relatorio">Ver meu relatório</button>
      ${botaoSocorro}
    </div>`, "centro");
  $("#sair").onclick = sair;
};

/* ---------- check-in ---------- */
const htmlFala = (texto) => `<div class="fala">${panda(32, { corpo: false, classe: "" })}<div class="msg">${esc(texto)}</div></div>`;
const htmlMinha = (texto) => `<div class="msg eu">${esc(texto)}</div>`;
function htmlRecibo(ef) {
  const momento = ef.tipo.startsWith("momento");
  const titulo = { momento_criado: "Momento salvo", momento_atualizado: "Momento atualizado", memoria_perfil_criada: "Memória salva", memoria_perfil_atualizada: "Memória atualizada" }[ef.tipo] || "Salvo";
  const datas = [ef.data_do_acontecimento && `aconteceu em ${dataDM(ef.data_do_acontecimento)}`, ef.data_do_registro && `registrado em ${dataDM(ef.data_do_registro)}`].filter(Boolean).join(", ");
  return `<div class="recibo" data-acao="${esc(ef.acao_id)}">
    <div class="cabeca">${I.ok} ${titulo}</div>
    <div class="resumo-recibo">${esc(ef.resumo)}</div>
    ${datas ? `<div class="mini">${datas}</div>` : ""}
    <div class="acoes"><button data-ir="${momento ? "momentos" : "memorias"}">Ver em ${momento ? "Momentos" : "Memórias"}</button>${ef.desfazivel ? '<button class="desfazer">Desfazer</button>' : ""}</div>
  </div>`;
}

TELAS.checkin = async () => {
  render(`${topo("Check-in", "inicio", '<button class="chip" id="nova">Nova conversa</button>')}
    <div class="chat" id="chat" aria-live="polite">${carregando("Abrindo a conversa…")}</div>
    <div class="rodape-chat">
      <div style="display:flex;justify-content:space-between;align-items:center">${botaoSocorro}<button class="link" id="concluir">Concluir check-in</button></div>
      <form class="entrada" id="form"><input id="texto" placeholder="Escreva aqui…" autocomplete="off" maxlength="4000" aria-label="Mensagem"><button class="enviar" id="enviar" aria-label="Enviar">${I.enviar}</button></form>
    </div>`);
  const $chat = $("#chat"), $texto = $("#texto"), $enviar = $("#enviar");
  const adicionar = (html) => { $chat.insertAdjacentHTML("beforeend", html); $chat.scrollTop = $chat.scrollHeight; return $chat.lastElementChild; };
  $("#concluir").onclick = () => ir("checkinFim");

  try {
    const ativo = await api("GET", "/v1/chat/ativo");
    if (ativo.conversa) estado.conversa = ativo.conversa;
    else estado.conversa = await api("POST", "/v1/chat/ativo", { conversa_esperada: null, confirmar_exclusao: false });
    $chat.innerHTML = "";
    const nome = nomePreferido();
    adicionar(htmlFala(`Oi${nome ? `, ${nome}` : ""}! O que você quer me contar hoje?`));
    (ativo.mensagens || []).forEach((m) => adicionar(m.papel === "usuario" ? htmlMinha(m.texto) : htmlFala(m.texto)));
  } catch (e) { $chat.innerHTML = `<div class="painel"><h3>Não consegui abrir a conversa</h3><p>${esc(mensagemDe(e))}</p></div>`; return; }

  async function enviar(mensagem, chave, $falhaAnterior) {
    $enviar.disabled = true;
    const $pensando = adicionar(`<div class="pensando" aria-label="Pensando"><i></i><i></i><i></i></div>`);
    try {
      const r = await api("POST", `/v1/chats/${estado.conversa.id}/turnos`, { mensagem }, { "Idempotency-Key": chave });
      $pensando.remove(); if ($falhaAnterior) $falhaAnterior.remove();
      adicionar(htmlFala(r.resposta));
      r.efeitos.forEach((ef) => adicionar(htmlRecibo(ef)));
      if (r.estado === "interrompido_por_risco") estado.turnoRisco = r.turno_id;
      if (r.estado !== "respondido") {
        adicionar(`<div class="aviso-turno"><strong>${r.estado === "interrompido_por_risco" ? "Você não está sozinho(a)" : "Pausei a conversa por segurança"}</strong>
          Fale com alguém agora: CVV 188 ou SAMU 192.<br><button class="btn pequeno" data-ir="apoio">Ver opções de apoio</button></div>`);
      }
    } catch (e) {
      $pensando.remove(); if ($falhaAnterior) $falhaAnterior.remove();
      (e.corpo?.efeitos || []).forEach((ef) => adicionar(htmlRecibo(ef)));
      const $falha = adicionar(`<div class="aviso-turno"><strong>Não consegui responder agora</strong>${esc(mensagemDe(e))}<br>
        <button class="btn pequeno contorno">Tentar de novo</button></div>`);
      // reenvia com a MESMA chave: o backend devolve o recibo sem duplicar nada
      $falha.querySelector("button").onclick = () => enviar(mensagem, chave, $falha);
    } finally { $enviar.disabled = false; $texto.focus(); }
  }

  $("#form").onsubmit = (e) => {
    e.preventDefault();
    const mensagem = $texto.value.trim();
    if (!mensagem || $enviar.disabled) return;
    $texto.value = "";
    adicionar(htmlMinha(mensagem));
    enviar(mensagem, uuid());
  };

  $chat.addEventListener("click", async (e) => {
    const botao = e.target.closest(".desfazer");
    if (!botao) return;
    const $recibo = botao.closest(".recibo");
    botao.disabled = true;
    try {
      await api("POST", `/v1/acoes/${$recibo.dataset.acao}/desfazer`);
      $recibo.classList.add("desfeito");
      botao.outerHTML = '<span class="mini">Desfeito</span>';
    } catch (err) { botao.disabled = false; $recibo.insertAdjacentHTML("beforeend", `<p class="erro">${esc(mensagemDe(err))}</p>`); }
  });

  $("#nova").onclick = () => {
    abrirModal(`<h3>Começar uma nova conversa?</h3><p>A conversa atual será apagada. Seus Momentos e Memórias continuam guardados.</p>
      <button class="btn" id="confirmar">Começar nova conversa</button><button class="btn contorno" data-fechar>Continuar a atual</button><p class="erro" id="erro"></p>`);
    $("#confirmar").onclick = async () => {
      try {
        estado.conversa = await api("POST", "/v1/chat/ativo", { conversa_esperada: estado.conversa.id, confirmar_exclusao: true });
        estado.turnoRisco = null;
        fecharModal(); ir("checkin");
      } catch (err) { $("#erro").textContent = mensagemDe(err); }
    };
  };
  $texto.focus();
};

TELAS.checkinFim = () => {
  render(`<div class="pilha"><div class="balao">Obrigado por conversar comigo hoje!</div>${panda(150)}
      <p class="subtitulo" style="margin-top:18px">O que você contou já está nos seus Momentos. Volte quando quiser.</p></div>
    <div class="empurra"><button class="btn" data-ir="inicio">Voltar ao início</button><button class="btn contorno" data-ir="momentos">Ver meus Momentos</button></div>`, "centro");
};

/* ---------- apoio ---------- */
TELAS.apoio = () => {
  render(`${topo("Apoio")}
    <h2 class="titulo">Você não está sozinho(a).</h2>
    <p class="subtitulo">Fale com alguém agora. Escolha uma opção:</p>
    <a class="ligar" href="tel:188"><span class="nome">Ligar para o CVV<small>Apoio emocional, 24 horas, gratuito</small></span><span class="numero">188</span></a>
    <a class="ligar samu" href="tel:192"><span class="nome">Ligar para o SAMU<small>Emergência médica</small></span><span class="numero">192</span></a>
    <div id="busca"></div>
    <div class="empurra"><button class="link" data-ir="inicio">Voltar ao início</button></div>`);
  const $busca = $("#busca");
  const painel = (icone, titulo, texto, extra = "") => `<div class="painel"><div class="icone">${icone}</div><h3>${titulo}</h3><p>${texto}</p>${extra}</div>`;

  const porCidade = (aviso = "") => {
    $busca.innerHTML = painel(I.pino, "Procurar por cidade ou CEP", `${aviso}Digite sua cidade ou CEP para ver pontos de apoio no mapa.`,
      `<input class="campo" id="lugar" placeholder="Ex.: Campinas ou 13010-000" style="margin-bottom:10px"><button class="btn" id="mapa">Buscar pontos de apoio</button>
       <button class="link" id="denovo">Usar minha localização</button>`);
    $("#mapa").onclick = () => {
      const lugar = $("#lugar").value.trim();
      if (lugar) window.open(`https://www.google.com/maps/search/${encodeURIComponent(`UPA UBS CAPS perto de ${lugar}`)}`, "_blank", "noopener");
    };
    $("#denovo").onclick = localizar;
  };

  const pedir = () => {
    $busca.innerHTML = painel(I.pino, "Quer ver unidades perto de você?",
      "Posso procurar UPA, UBS e CAPS em até 5 km. Preciso da sua localização e não guardo essa informação.",
      `<button class="btn" id="permitir">Permitir localização</button><button class="link" id="cidade">Prefiro digitar a cidade ou o CEP</button>`);
    $("#permitir").onclick = localizar;
    $("#cidade").onclick = () => porCidade();
  };

  const localizar = () => {
    if (!navigator.geolocation) return porCidade("Este navegador não oferece localização. ");
    $busca.innerHTML = carregando("Pegando sua localização…");
    navigator.geolocation.getCurrentPosition(
      (pos) => buscar(pos.coords.latitude, pos.coords.longitude),
      (erro) => porCidade(erro.code === 1 ? "A localização não foi liberada no navegador. " : "Não consegui pegar sua localização. "),
      { timeout: 12000, maximumAge: 60000 });
  };

  const buscar = async (latitude, longitude) => {
    $busca.innerHTML = carregando("Buscando unidades perto de você…");
    let r = null;
    try {
      // depois de um alerta usa a rota do produto; pelo botão de ajuda, a rota do protótipo
      if (estado.turnoRisco) {
        try { r = await api("POST", "/v1/apoio-proximo", { turno_id: estado.turnoRisco, latitude, longitude }); }
        catch (e) { if (e instanceof ErroApi && [404, 409].includes(e.status)) estado.turnoRisco = null; else throw e; }
      }
      if (!r) r = await api("POST", "/dev/apoio-proximo", { latitude, longitude });
    } catch (e) {
      if (!(e instanceof ErroApi)) {
        $busca.innerHTML = painel(I.semRede, "Sem internet agora", "Não consegui buscar os pontos de apoio. Os botões de ligar continuam funcionando.", '<button class="btn" id="denovo">Tentar de novo</button>');
        $("#denovo").onclick = localizar; return;
      }
      return porCidade(`${esc(e.message)} `);
    }
    mostrar(r);
  };

  const mostrar = (r) => {
    const detalhe = r.motivo ? `<p class="detalhe">${esc(r.motivo)}</p>` : "";
    if (r.estado === "indisponivel") {
      $busca.innerHTML = painel(I.pino, "Não consegui buscar agora", "Os botões de ligar acima continuam funcionando.",
        `${detalhe}<button class="btn" id="denovo" style="margin-top:12px">Tentar de novo</button><button class="link" id="cidade">Procurar por cidade ou CEP</button>`);
      $("#denovo").onclick = localizar; $("#cidade").onclick = () => porCidade(); return;
    }
    if (!r.unidades.length) {
      $busca.innerHTML = painel(I.pino, "Nenhuma unidade em 5 km", "Não achei UPA, UBS ou CAPS por perto. Os botões de ligar continuam funcionando.",
        '<button class="btn contorno" id="cidade">Procurar no mapa</button>');
      $("#cidade").onclick = () => porCidade(); return;
    }
    const faltou = r.categorias_indisponiveis.map((c) => SIGLAS[c] || c);
    $busca.innerHTML = `<h3 class="secao">Unidades de apoio perto de você</h3><div class="lista">` +
      r.unidades.map((u) => `<div class="cartao unidade"><div><h4>${esc(u.nome)}</h4><div class="mini">${esc(u.endereco)}</div>
          <div class="etiquetas" style="margin-top:6px"><span class="etiqueta forte">${esc(SIGLAS[u.categoria] || u.categoria)}</span><span class="mini">${km(u.distancia_metros)}</span></div></div>
          ${u.link_mapa ? `<a class="btn pequeno" target="_blank" rel="noopener" href="${esc(u.link_mapa)}">Abrir no mapa</a>` : ""}</div>`).join("") + `</div>` +
      (faltou.length ? `<div class="aviso-turno" style="margin:10px 0 0"><strong>Não consegui buscar ${esc(faltou.join(", "))} agora</strong>Os outros resultados continuam valendo.${detalhe}</div>` : "") +
      `<p class="mini" style="text-align:center;margin-top:12px">Confirme o horário de atendimento antes de ir.</p>`;
  };

  pedir();
};

/* ---------- Momentos ---------- */
const etiquetasEmocoes = (lista) => (lista || []).map((e) => `<span class="etiqueta">${esc(emocao(e.rotulo || e.grupo))}</span>`).join("");
TELAS.momentos = async () => {
  render(`${topo("Momentos")}<div class="lista" id="lista">${carregando()}</div>
    <div class="empurra"><p class="mini" style="text-align:center;margin:0">Para registrar um novo Momento, conte no check-in.</p><button class="btn" data-ir="checkin">Ir para o check-in</button></div>`);
  const $lista = $("#lista");
  const cache = {};
  async function carregar(cursor) {
    try {
      const r = await api("GET", "/v1/momentos" + (cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""));
      if (!cursor) $lista.innerHTML = "";
      $tela.querySelector("#mais")?.remove();
      if (!r.itens.length && !cursor) { $lista.innerHTML = `<p class="vazio">Ainda não há Momentos.<br>Eles aparecem quando você conta algo no check-in.</p>`; return; }
      r.itens.forEach((m) => {
        cache[m.id] = m;
        $lista.insertAdjacentHTML("beforeend", `<button class="cartao clicavel" data-id="${esc(m.id)}">
          <div><span class="selo">${dataCurta(m.data_do_acontecimento || m.data_do_registro)}</span>
          <div class="resumo">${esc(m.resumo)}</div>
          <div class="etiquetas"><span class="etiqueta forte">${esc(CATEGORIAS[m.categoria] || m.categoria)}</span>${etiquetasEmocoes(m.emocoes)}</div></div>
          <span style="color:var(--cinza)">${I.seta}</span></button>`);
      });
      if (r.proximo_cursor) {
        $lista.insertAdjacentHTML("beforeend", `<button class="link" id="mais">Carregar mais</button>`);
        $tela.querySelector("#mais").onclick = () => carregar(r.proximo_cursor);
      }
    } catch (e) { $lista.innerHTML = `<div class="painel"><h3>Não consegui carregar os Momentos</h3><p>${esc(mensagemDe(e))}</p></div>`; }
  }
  $lista.addEventListener("click", (e) => { const c = e.target.closest("[data-id]"); if (c) TELAS.momento(cache[c.dataset.id]); });
  carregar();
};
TELAS.momento = (m) => {
  render(`${topo("Momento", "momentos")}
    <span class="selo" style="align-self:flex-start">${dataCurta(m.data_do_acontecimento || m.data_do_registro)}</span>
    <h2 class="titulo" style="font-size:20px;margin-top:8px">${esc(m.resumo)}</h2>
    <div class="etiquetas" style="margin-bottom:16px"><span class="etiqueta forte">${esc(CATEGORIAS[m.categoria] || m.categoria)}</span>${m.envolve_conflito ? '<span class="etiqueta">envolve conflito</span>' : ""}</div>
    <div class="lista">
      <div class="cartao"><div class="mini">O que você escreveu</div><p style="margin:6px 0 0;font-size:14px">${esc(m.trecho_original)}</p></div>
      <div class="cartao"><div class="mini">Emoções</div><div class="etiquetas" style="margin-top:8px">${etiquetasEmocoes(m.emocoes) || '<span class="mini">Nenhuma identificada</span>'}</div>
        <p class="mini" style="margin:10px 0 0">${CLASSIFICACAO[m.estado_classificacao] || ""}. É uma inferência sobre o texto, nunca um diagnóstico.</p></div>
      <div class="cartao"><div class="mini">Aconteceu em ${dataCurta(m.data_do_acontecimento)}, registrado em ${dataCurta(m.data_do_registro)}</div></div>
    </div>`);
};

/* ---------- Memórias ---------- */
TELAS.memorias = async (aba = "ativo") => {
  render(`${topo("Memórias")}
    <div class="abas" role="tablist"><button role="tab" data-aba="ativo" aria-selected="${aba === "ativo"}">Ativas</button><button role="tab" data-aba="arquivado" aria-selected="${aba === "arquivado"}">Arquivadas</button></div>
    <div class="lista" id="lista">${carregando()}</div>
    <div class="empurra">${aba === "ativo" ? '<button class="btn" id="adicionar">Adicionar memória</button>' : ""}</div>`);
  $tela.querySelectorAll("[data-aba]").forEach((b) => { b.onclick = () => TELAS.memorias(b.dataset.aba); });
  const $lista = $("#lista");
  const itens = {};
  try {
    const r = await api("GET", `/v1/perfil/memorias?estado=${aba}`);
    $lista.innerHTML = r.itens.length
      ? r.itens.map((m) => { itens[m.id] = m; return `<div class="cartao" data-id="${esc(m.id)}">
          <div class="resumo" style="margin-top:0">${esc(m.texto)}</div><span class="etiqueta">${esc(ORIGENS[m.origem] || m.origem)}</span>
          ${aba === "ativo" ? '<div class="acoes"><button class="editar">Editar</button><button class="excluir">Excluir</button></div>' : ""}</div>`; }).join("")
      : `<p class="vazio">${aba === "ativo" ? "Nenhuma memória ainda.<br>O que você contar sobre você no check-in aparece aqui." : "Nenhuma memória arquivada."}</p>`;
  } catch (e) { $lista.innerHTML = `<div class="painel"><h3>Não consegui carregar as Memórias</h3><p>${esc(mensagemDe(e))}</p></div>`; }

  const formulario = (titulo, texto, salvar) => {
    abrirModal(`<h3>${titulo}</h3><textarea class="campo" id="texto" maxlength="500" placeholder="Ex.: Prefiro ser chamada de Vi">${esc(texto)}</textarea>
      <button class="btn" id="salvar">Salvar</button><button class="btn contorno" data-fechar>Cancelar</button><p class="erro" id="erro"></p>`);
    $("#salvar").onclick = async () => {
      const valor = $("#texto").value.trim();
      if (!valor) return;
      try { await salvar(valor); fecharModal(); TELAS.memorias("ativo"); }
      catch (err) { $("#erro").textContent = err.status === 409 ? "Esta memória mudou em outro lugar. Feche e abra de novo." : mensagemDe(err); }
    };
  };
  $lista.addEventListener("click", (e) => {
    const card = e.target.closest("[data-id]");
    if (!card) return;
    const m = itens[card.dataset.id];
    if (e.target.closest(".editar")) formulario("Editar memória", m.texto, (texto) => api("PATCH", `/v1/perfil/memorias/${m.id}`, { revisao: m.revisao, texto }));
    if (e.target.closest(".excluir")) {
      abrirModal(`<h3>Excluir esta memória?</h3><p>${esc(m.texto)}</p>
        <button class="btn perigo" id="confirmar">Excluir</button><button class="btn contorno" data-fechar>Cancelar</button><p class="erro" id="erro"></p>`);
      $("#confirmar").onclick = async () => {
        try { await api("DELETE", `/v1/perfil/memorias/${m.id}`, { revisao: m.revisao }); fecharModal(); TELAS.memorias(aba); }
        catch (err) { $("#erro").textContent = mensagemDe(err); }
      };
    }
  });
  const $adicionar = $tela.querySelector("#adicionar");
  if ($adicionar) $adicionar.onclick = () => formulario("Adicionar memória", "", (texto) => api("POST", "/v1/perfil/memorias", { tipo: "nota", texto, origem: "edicao_direta" }));
};

/* ---------- relatório ---------- */
TELAS.relatorio = async () => {
  const hoje = isoLocal(new Date());
  const periodos = { 7: [diasAtras(6), hoje], 30: [diasAtras(29), hoje], mes: [`${hoje.slice(0, 8)}01`, hoje] };
  render(`${topo("Seu relatório")}
    <p class="subtitulo">Escolha o período que você quer ver.</p>
    <div class="periodos">
      <button class="periodo" data-p="7">Últimos 7 dias</button><button class="periodo" data-p="30">Últimos 30 dias</button>
      <button class="periodo" data-p="mes">Este mês</button><button class="periodo" data-p="livre">Escolher datas</button>
    </div>
    <div class="datas"><div><label class="rotulo" for="inicio">De</label><input type="date" class="campo" id="inicio"></div><div><label class="rotulo" for="fim">Até</label><input type="date" class="campo" id="fim"></div></div>
    <div class="explica"><strong>O que aparece no relatório</strong><ul><li>Quantos Momentos você registrou</li><li>Momentos por categoria</li><li>Emoções mais frequentes</li><li>Um resumo escrito, quando disponível</li></ul></div>
    <div id="anteriores"></div>
    <div class="empurra"><button class="btn" id="gerar">Gerar relatório</button><p class="erro" id="erro"></p></div>`);
  const $i = $("#inicio"), $f = $("#fim");
  const escolher = (p) => {
    $tela.querySelectorAll(".periodo").forEach((b) => b.setAttribute("aria-pressed", b.dataset.p === p));
    if (periodos[p]) [$i.value, $f.value] = periodos[p];
  };
  escolher("30");
  $tela.querySelectorAll(".periodo").forEach((b) => { b.onclick = () => escolher(b.dataset.p); });
  [$i, $f].forEach((c) => c.addEventListener("input", () => escolher("livre")));
  $("#gerar").onclick = async () => {
    if (!$i.value || !$f.value || $i.value > $f.value) { $("#erro").textContent = "Escolha um período válido."; return; }
    try {
      const r = await api("POST", "/v1/relatorios", { inicio: $i.value, fim: $f.value }, { "Idempotency-Key": uuid() });
      TELAS.preparando(r.relatorio_id, $i.value, $f.value);
    } catch (e) { $("#erro").textContent = mensagemDe(e); }
  };
  try {
    const r = await api("GET", "/v1/relatorios");
    const prontos = r.itens.filter((x) => x.estado === "concluido").slice(0, 3);
    const $ant = $tela.querySelector("#anteriores");
    if (prontos.length && $ant) {
      $ant.innerHTML = `<h3 class="secao">Relatórios anteriores</h3><div class="lista">` + prontos.map((x) =>
        `<button class="cartao clicavel" data-rel="${esc(x.id)}"><div><strong style="font-size:13.5px">${dataCurta(x.periodo_inicio)} a ${dataCurta(x.periodo_fim)}</strong><div class="mini">${x.contagens?.total ?? 0} Momentos</div></div><span>${I.seta}</span></button>`).join("") + "</div>";
      $ant.onclick = (e) => { const c = e.target.closest("[data-rel]"); if (c) TELAS.pronto(prontos.find((x) => x.id === c.dataset.rel)); };
    }
  } catch { /* a lista de anteriores é opcional */ }
};

TELAS.preparando = (id, inicio, fim) => {
  const etapas = (fase) => [["Pedido recebido", "ok"], ["Contando seus Momentos", fase === 1 ? "vez" : fase > 1 ? "ok" : ""], ["Relatório pronto", fase > 1 ? "ok" : ""]]
    .map(([t, c]) => `<div class="etapa"><span class="marcador ${c}">${c === "ok" ? I.ok : ""}</span>${t}</div>`).join("");
  render(`${topo("Seu relatório", "relatorio")}
    <div style="text-align:center;margin:12px 0 20px">${panda(64, { corpo: false })}
      <h2 class="titulo" style="margin-top:12px">Preparando seu relatório</h2><p class="subtitulo">${dataCurta(inicio)} a ${dataCurta(fim)}</p></div>
    <div id="etapas">${etapas(1)}</div>
    <p class="mini" id="dica" style="text-align:center;margin-top:14px">Pode levar alguns instantes. Você pode sair daqui: o relatório continua sendo preparado.</p>
    <div class="empurra"><button class="btn contorno" data-ir="inicio">Voltar ao início</button></div>`);
  const comeco = Date.now();
  const consultar = async () => {
    const $etapas = $tela.querySelector("#etapas");
    if (!$etapas) return; // saiu da tela
    try {
      const r = await api("GET", `/v1/relatorios/${id}`);
      if (r.estado === "concluido") { $etapas.innerHTML = etapas(2); setTimeout(() => TELAS.pronto(r), 500); return; }
      if (r.estado === "falhou") { $tela.querySelector("#dica").textContent = "Não consegui preparar o relatório. Volte e gere de novo."; return; }
      if (Date.now() - comeco > 20000) $tela.querySelector("#dica").textContent = "Está demorando. O worker está rodando? (python backend/scripts/worker.py)";
    } catch { /* tenta de novo no próximo ciclo */ }
    setTimeout(consultar, 2000);
  };
  setTimeout(consultar, 1200);
};

TELAS.pronto = (r) => {
  const c = r.contagens || {};
  const cats = Object.entries(c.categorias || {}).sort((a, b) => b[1] - a[1]);
  const maior = Math.max(1, ...cats.map(([, n]) => n));
  const rotulos = Object.entries(c.rotulos || {}).filter(([k]) => k !== "neutral").sort((a, b) => b[1] - a[1]).slice(0, 5);
  const cob = r.cobertura || {};
  render(`${topo("Seu relatório", "relatorio")}
    <p class="subtitulo">${dataCurta(r.periodo_inicio)} a ${dataCurta(r.periodo_fim)}</p>
    <div class="lista">
      <div class="cartao total"><b>${c.total ?? 0}</b><div><strong>Momentos</strong><div class="mini">no período${c.conflitos ? `, ${c.conflitos} com conflito` : ""}</div></div></div>
      <div class="cartao"><strong style="font-size:13.5px">Por categoria</strong>
        ${cats.length ? cats.map(([k, n]) => `<div class="barra"><span>${esc(CATEGORIAS[k] || k)}</span><span class="trilho"><i style="width:${(n / maior) * 100}%"></i></span><span>${n}</span></div>`).join("") : '<p class="mini">Sem Momentos no período.</p>'}</div>
      <div class="cartao"><strong style="font-size:13.5px">Emoções mais frequentes</strong>
        <div class="etiquetas" style="margin-top:8px">${rotulos.length ? rotulos.map(([k, n]) => `<span class="etiqueta">${esc(emocao(k))} (${n})</span>`).join("") : '<span class="mini">Nenhuma emoção identificada.</span>'}</div>
        <p class="mini" style="margin:10px 0 0">Classificação automática${cob.total ? `: ${cob.classificada || 0} de ${cob.total} Momentos` : ""}.</p></div>
      ${r.observacoes ? `<div class="explica" style="margin:0"><strong>Resumo escrito</strong><p style="margin:6px 0 0;line-height:1.55">${esc(r.observacoes)}</p></div>` : ""}
    </div>
    <div class="empurra"><button class="btn" id="pdf">Salvar em PDF</button><button class="link" data-ir="inicio">Voltar ao início</button></div>`);
  $("#pdf").onclick = () => window.print();
};

/* ---------- início do app ---------- */
if (estado.token) entrarNoApp(); else ir("login");
