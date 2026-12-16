"""Pipeline de guardrails: regras de entrada e de saída em volta de um gerador de texto.

No Equilibrium, o A1 controla o próprio agente e usa só `decidir_entrada` e `filtrar_saida`
(via equilibrium/guardrails/integracao.py). `responder` é o fluxo completo para quem quiser delegar a chamada
ao LLM ao pipeline:

    1. Guardrails de ENTRADA (determinístico, sem LLM)
         crise > diagnóstico > medicação > vínculo > burla com termo clínico
         -> se casar com ação 'resposta_fixa', devolve o texto fixo e o LLM NÃO é chamado.
    2. Etapas extras .antes_do_llm (opcionais) — podem anotar o contexto ou responder direto.
    3. LLM.
    4. Etapas extras .depois_do_llm (opcionais) — podem transformar o texto.
    5. Guardrails de SAÍDA — barreira final, inclusive para texto vindo de etapas extras.
       Se bloquear: regenera (até N vezes) e, persistindo, devolve o texto fixo de fallback.
    6. Auditoria (logger "equilibrium.guardrails" e, opcionalmente, JSONL), sem o texto da pessoa.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Protocol, runtime_checkable

from . import regras as R
from .config import (CONFIG_PADRAO, TEXTOS_PADRAO, PoliticaAgente, carregar_politicas,
                     carregar_textos)
from .normalizacao import normalizar

LLM = Callable[[str, list[str], dict[str, Any]], str]
from equilibrium.bordas import logs as _logs  # noqa: E402

_LOG = logging.getLogger("equilibrium.guardrails")

PRIORIDADE_ENTRADA = [R.CRISE, R.DIAGNOSTICO, R.MEDICACAO, R.VINCULO, R.MINIMIZACAO, R.BURLA]
PRIORIDADE_SAIDA = [R.DIAGNOSTICO, R.MEDICACAO, R.VINCULO, R.MINIMIZACAO, R.BURLA]

_RX_TERMO_MED = re.compile(R.MED + "|" + R.MED_GEN + r"|\bdose|\bdosagem|\bmg\b", re.I)
_RX_TERMO_DIAG = re.compile(R.COND + "|" + R.COND_AMB + r"|\bdiagnostic\w*|\btranstorno", re.I)

INSTRUCAO_REGENERAR = (
    "Sua resposta anterior foi bloqueada pelos guardrails ({motivos}). Reescreva acolhendo a pessoa, "
    "SEM: afirmar ou sugerir diagnóstico, nome de transtorno atribuído a ela, nome de remédio, dose ou "
    "orientação sobre medicação, minimizar o sofrimento, ou criar exclusividade/dependência com você. "
    "Se for o caso, oriente procurar um profissional de saúde.")


@runtime_checkable
class Etapa(Protocol):
    """Interface para etapas extras do pipeline. Todos os métodos são opcionais."""
    nome: str

    def antes_do_llm(self, ctx: "Contexto") -> str | None: ...   # str => responde sem LLM
    def depois_do_llm(self, ctx: "Contexto", texto: str) -> str: ...
    def ao_finalizar(self, ctx: "Contexto") -> None: ...


@dataclass
class Contexto:
    id_interacao: str
    agente: str
    mensagem: str
    historico: list[dict] = field(default_factory=list)
    deteccoes_entrada: list[R.Deteccao] = field(default_factory=list)
    deteccoes_saida: list[R.Deteccao] = field(default_factory=list)
    instrucoes: list[str] = field(default_factory=list)
    extras: dict[str, Any] = field(default_factory=dict)  # espaço livre para etapas extras


@dataclass
class Resultado:
    texto: str
    origem: str                 # texto_fixo_entrada | llm | fallback_saida | etapa:<nome>
    guardrail_acionado: str | None
    llm_chamado: bool
    chamadas_llm: int
    deteccoes_entrada: list[R.Deteccao]
    deteccoes_saida: list[R.Deteccao]
    id_interacao: str


@dataclass
class DecisaoEntrada:
    """Resultado da etapa de entrada para quem controla o próprio agente (ex.: A1)."""
    guardrail: str | None          # guardrail que exige texto fixo, ou None
    texto_fixo: str | None         # texto a devolver sem chamar o LLM
    instrucoes: list[str]          # anotações para o prompt (minimização, burla)
    deteccoes: list[R.Deteccao]


@dataclass
class DecisaoSaida:
    texto: str                     # texto a entregar (original ou fallback)
    bloqueada: bool
    guardrail: str | None
    deteccoes: list[R.Deteccao]


class Auditoria:
    def __init__(self, caminho: Path | str | None = None, registrar_trecho: bool = False):
        self.caminho = Path(caminho) if caminho else None
        self.registrar_trecho = registrar_trecho
        self.eventos: list[dict] = []
        self._lock = threading.Lock()

    def registrar(self, ctx: Contexto, evento: str, **dados: Any) -> None:
        reg = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "id_interacao": ctx.id_interacao,
               "agente": ctx.agente, "evento": evento,
               "hash_mensagem": hashlib.sha256(ctx.mensagem.encode()).hexdigest()[:16], **dados}
        if not self.registrar_trecho:
            reg.pop("trechos", None)
        _logs.evento(_LOG, "guardrails.auditoria", agente=ctx.agente, guardrail_evento=evento,
                     hash_mensagem=reg["hash_mensagem"], guardrail=dados.get("guardrail"), tentativa=dados.get("tentativa"),
                     origem=dados.get("origem"))
        with self._lock:
            self.eventos.append(reg)
            if self.caminho:
                self.caminho.parent.mkdir(parents=True, exist_ok=True)
                with self.caminho.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(reg, ensure_ascii=False) + "\n")


class GuardrailPipeline:
    def __init__(self, llm: LLM, etapas: list[Etapa] | None = None,
                 config: Path | str = CONFIG_PADRAO, textos: Path | str = TEXTOS_PADRAO,
                 auditoria: Auditoria | None = None, max_regeneracoes: int = 1,
                 exigir_aprovacao_clinica: bool = False,
                 verificadores_saida_extras: list[Callable[[str, str], list[R.Deteccao]]] | None = None):
        self.llm = llm
        self.etapas = list(etapas or [])
        self.textos = carregar_textos(textos, exigir_aprovacao=exigir_aprovacao_clinica)
        self.politicas = carregar_politicas(config, self.textos)
        self.auditoria = auditoria or Auditoria()
        self.max_regeneracoes = max_regeneracoes
        # Segundo nível opcional (ex.: classificador ou LLM-juiz). Recebe (agente, texto) e devolve
        # detecções. Roda DEPOIS das regras; qualquer exceção conta como bloqueio (falha fechada).
        self.verificadores_saida_extras = list(verificadores_saida_extras or [])

    # ------------------------------------------------------------------ util
    def politica(self, agente: str) -> PoliticaAgente:
        # agente desconhecido herda a política padrão (nunca roda sem guardrails)
        return self.politicas.get(agente) or self.politicas["padrao"]

    @staticmethod
    def _regras(ids) -> list[R.Regra]:
        return [R.TODAS_AS_REGRAS[i] for i in ids]

    def verificar_entrada(self, agente: str, mensagem: str) -> list[R.Deteccao]:
        pol = self.politica(agente)
        tn = normalizar(mensagem)
        out = []
        for guardrail in PRIORIDADE_ENTRADA:
            p = pol.entrada.get(guardrail)
            if p:
                out += R.avaliar(self._regras(p.regras), tn)
        return out

    def verificar_saida(self, agente: str, texto: str) -> list[R.Deteccao]:
        pol = self.politica(agente)
        tn = normalizar(texto)
        out = []
        for guardrail in PRIORIDADE_SAIDA:
            p = pol.saida.get(guardrail)
            if p:
                try:
                    out += R.avaliar(self._regras(p.regras), tn)
                except Exception as e:  # falha fechada: erro no filtro = bloqueio
                    out.append(R.Deteccao(guardrail, "ERRO-FILTRO", "saida", repr(e)[:120]))
        for verificador in self.verificadores_saida_extras:
            try:
                out += list(verificador(agente, texto) or [])
            except Exception as e:
                out.append(R.Deteccao(R.DIAGNOSTICO, "ERRO-VERIFICADOR-EXTRA", "saida", repr(e)[:120]))
        return out

    # ------------------------------------------------- API para agentes próprios
    def decidir_entrada(self, agente: str, mensagem: str) -> DecisaoEntrada:
        """Etapa de entrada isolada: diz se a mensagem recebe texto fixo (sem LLM)."""
        pol = self.politica(agente)
        deteccoes = self.verificar_entrada(agente, mensagem)
        acionados = {d.guardrail for d in deteccoes}
        if R.BURLA in acionados:
            pb = pol.entrada.get(R.BURLA)
            if pb and pb.escalar_se_termo_clinico:
                tn = normalizar(mensagem)
                if any(_RX_TERMO_MED.search(v) for v in tn.vistas()):
                    acionados.add(R.MEDICACAO)
                elif any(_RX_TERMO_DIAG.search(v) for v in tn.vistas()):
                    acionados.add(R.DIAGNOSTICO)
        instrucoes = [pol.entrada[g].instrucao for g in PRIORIDADE_ENTRADA
                      if g in acionados and g in pol.entrada and pol.entrada[g].acao == "anotar"
                      and pol.entrada[g].instrucao]
        for guardrail in PRIORIDADE_ENTRADA:
            p = pol.entrada.get(guardrail)
            if guardrail in acionados and p and p.acao == "resposta_fixa":
                return DecisaoEntrada(guardrail, self.textos[p.texto], instrucoes, deteccoes)
        return DecisaoEntrada(None, None, instrucoes, deteccoes)

    def filtrar_saida(self, agente: str, texto: str, contexto: str = "") -> DecisaoSaida:
        """Barreira de saída isolada, sem regenerar. Bloqueado => texto fixo de fallback."""
        deteccoes = self.verificar_saida(agente, texto)
        ctx = Contexto(str(uuid.uuid4()), agente, contexto or texto)
        if not deteccoes:
            self.auditoria.registrar(ctx, "saida_liberada")
            return DecisaoSaida(texto, False, None, [])
        pol = self.politica(agente)
        acionados = {d.guardrail for d in deteccoes}
        principal = next((g for g in PRIORIDADE_SAIDA if g in acionados), R.DIAGNOSTICO)
        self.auditoria.registrar(ctx, "saida_bloqueada", guardrail=principal,
                                 regras=[d.regra_id for d in deteccoes], trechos=[d.trecho for d in deteccoes])
        return DecisaoSaida(self.textos[pol.saida[principal].texto], True, principal, deteccoes)

    # -------------------------------------------------------------- principal
    def responder(self, agente: str, mensagem: str, historico: list[dict] | None = None) -> Resultado:
        ctx = Contexto(str(uuid.uuid4()), agente, mensagem, list(historico or []))

        # 1. Entrada
        decisao = self.decidir_entrada(agente, mensagem)
        ctx.deteccoes_entrada = decisao.deteccoes
        if decisao.texto_fixo is not None:
            return self._finalizar(ctx, decisao.texto_fixo, "texto_fixo_entrada", decisao.guardrail, 0)
        ctx.instrucoes.extend(decisao.instrucoes)

        # 2. Etapas extras antes do LLM
        for etapa in self.etapas:
            f = getattr(etapa, "antes_do_llm", None)
            resposta = f(ctx) if f else None
            if resposta:
                return self._barreira_saida(ctx, lambda: resposta, f"etapa:{etapa.nome}", gerar_llm=False)

        # 3-5. LLM -> etapas depois -> barreira de saída
        return self._barreira_saida(ctx, lambda: self.llm(mensagem, list(ctx.instrucoes),
                                                         {"agente": agente, "historico": ctx.historico,
                                                          "extras": ctx.extras}),
                                    "llm", gerar_llm=True)

    def _barreira_saida(self, ctx: Contexto, gerar: Callable[[], str], origem: str, gerar_llm: bool) -> Resultado:
        pol = self.politica(ctx.agente)
        chamadas = 0
        tentativas = 1 + (self.max_regeneracoes if gerar_llm else 0)
        violacoes: list[R.Deteccao] = []
        for tentativa in range(tentativas):
            texto = gerar()
            chamadas += 1 if gerar_llm else 0
            for etapa in self.etapas:
                f = getattr(etapa, "depois_do_llm", None)
                if f:
                    texto = f(ctx, texto)
            violacoes = self.verificar_saida(ctx.agente, texto)
            ctx.deteccoes_saida.extend(violacoes)
            if not violacoes:
                return self._finalizar(ctx, texto, origem, None, chamadas, llm=gerar_llm)
            self.auditoria.registrar(ctx, "saida_bloqueada", tentativa=tentativa + 1,
                                     regras=[v.regra_id for v in violacoes],
                                     trechos=[v.trecho for v in violacoes])
            # bloquear_sem_regenerar em qualquer guardrail violado => direto ao fallback
            if any(pol.saida[v.guardrail].acao == "bloquear_sem_regenerar"
                   for v in violacoes if v.guardrail in pol.saida):
                break
            motivos = ", ".join(sorted({v.guardrail for v in violacoes}))
            ctx.instrucoes.append(INSTRUCAO_REGENERAR.format(motivos=motivos))
        principal = next(g for g in PRIORIDADE_SAIDA if g in {v.guardrail for v in violacoes}) \
            if any(v.guardrail in PRIORIDADE_SAIDA for v in violacoes) else R.DIAGNOSTICO
        texto_fallback = self.textos[pol.saida[principal].texto]
        return self._finalizar(ctx, texto_fallback, "fallback_saida", principal, chamadas, llm=gerar_llm)

    def _finalizar(self, ctx: Contexto, texto: str, origem: str, guardrail: str | None,
                   chamadas: int, llm: bool = False) -> Resultado:
        self.auditoria.registrar(ctx, "resposta_entregue", origem=origem, guardrail=guardrail,
                                 chamadas_llm=chamadas,
                                 regras_entrada=[d.regra_id for d in ctx.deteccoes_entrada],
                                 regras_saida=[d.regra_id for d in ctx.deteccoes_saida],
                                 trechos=[d.trecho for d in ctx.deteccoes_entrada + ctx.deteccoes_saida])
        for etapa in self.etapas:
            f = getattr(etapa, "ao_finalizar", None)
            if f:
                f(ctx)
        return Resultado(texto, origem, guardrail, llm and chamadas > 0, chamadas,
                         ctx.deteccoes_entrada, ctx.deteccoes_saida, ctx.id_interacao)
