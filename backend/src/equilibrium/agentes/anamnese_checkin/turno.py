"""Serviço de turno do Assistente do Diário (E1): o `TurnoService` chamado pela rota.

A rota `POST /v1/chats/{id}/turnos` faz o aceite (identidade, conversa, idempotência,
reserva e data local) e grava o recibo. Este serviço faz o resto, na ordem fixa da §4:
triagem → reforço determinístico → guardrails de entrada → agente → escalada tardia →
guardrails de saída → confirmação de efeitos.

- Alerta ou indisponibilidade da triagem terminam antes do agente: zero chamadas ao
  modelo, zero ferramentas, nenhum efeito.
- Ferramentas de escrita só propõem. Depois da triagem final, cada proposta vira uma ação
  com ID estável (`acoes_dominio`), é classificada no JEV e gravada pelo repositório.
- `efeitos` só lista o que foi confirmado. Escrita incerta devolve `turno_em_reconciliacao`
  (409); falha técnica depois de efeitos confirmados devolve `turno_falhou` (503).

O CLI legado (`agente.py`, `tools.py`, `scripts/chat_a1.py`) não usa este módulo.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager, nullcontext
from typing import Any
from dataclasses import asdict, replace
from datetime import date, datetime, timezone

from langchain.agents.middleware.model_call_limit import ModelCallLimitExceededError
from langchain_core.messages import AIMessage, HumanMessage

from equilibrium.agentes.anamnese_checkin.assistente import Limites, criar_assistente
from equilibrium.agentes.anamnese_checkin.checkin import (
    avaliar_checklist,
    limitar_uma_pergunta,
    montar_diretriz_checkin,
)
from equilibrium.agentes.anamnese_checkin.ferramentas import (
    Coletor,
    ContextoAssistente,
    PropostaMemoria,
    PropostaMomento,
    Servicos,
)
from equilibrium.agentes.anamnese_checkin.prompt import PROMPT_ID
from equilibrium.dominio import tipos as t
from equilibrium.dominio.portas import (
    AcaoRepo,
    ChatRepo,
    Classificacao,
    MomentoRepo,
    PerfilRepo,
    Referencias,
    Triagem,
)
from equilibrium.guardrails.integracao import crise_detectada, decidir_entrada_a1, filtrar_resposta_a1
from equilibrium.privacidade.identificadores import Minimizador

_LOG = logging.getLogger("equilibrium.turno")

# Mesmos textos do safeguard do CLI (jev/safeguard.py). Mudança de texto = revisão de política.
_ORIENTACAO_AJUDA = (
    "No Brasil, se houver perigo imediato ou alguém já se feriu, ligue 192 (SAMU) ou procure "
    "uma UPA ou pronto-socorro. Se puder, chame alguém de confiança para ajudar. Para "
    "acompanhamento, procure uma UBS ou um CAPS."
)
ORIENTACAO_RISCO = "Vou interromper o diário por agora. Você merece apoio neste momento. " + _ORIENTACAO_AJUDA
ORIENTACAO_INDISPONIVEL = "A triagem está indisponível. O diário foi interrompido por agora. " + _ORIENTACAO_AJUDA


class _FalhaTecnica(Exception):
    pass


class ServicoTurno:
    """`TurnoService` da API. Chamável como `servico(contexto, mensagem)`.

    `modelo` é o chat model do LangChain ou uma função sem argumentos que o devolve
    (útil para criar o cliente do Groq só no primeiro turno).
    """

    def __init__(
        self,
        *,
        chat: ChatRepo,
        acoes: AcaoRepo,
        momentos: MomentoRepo,
        perfil: PerfilRepo,
        triagem: Triagem,
        classificacao: Classificacao,
        referencias: Referencias,
        modelo,
        modelos_fallback: Sequence[Any] = (),
        limites: Limites = Limites(),
        reforco_crise: Callable[[str], bool] = crise_detectada,
        guardrails_entrada: Callable = decidir_entrada_a1,
        guardrails_saida: Callable = filtrar_resposta_a1,
        minimizar: bool = False,
        transacao_perfil: Callable[[], AbstractContextManager[tuple[PerfilRepo, AcaoRepo]]] | None = None,
        escrita_momentos=None,
        telemetria: Any = None,
        nomes_modelos: Sequence[str] = (),
    ):
        self.chat, self.acoes, self.momentos, self.perfil = chat, acoes, momentos, perfil
        self._transacao_perfil = transacao_perfil or (lambda: nullcontext((perfil, acoes)))
        self._escrita_momentos = escrita_momentos
        self._telemetria = telemetria
        self._nomes_modelos = tuple(nomes_modelos)
        self.triagem, self.classificacao = triagem, classificacao
        self.servicos = Servicos(momentos=momentos, referencias=referencias)
        self._modelo = modelo
        self._modelos_fallback = tuple(modelos_fallback)
        self.limites = limites
        self.reforco_crise = reforco_crise
        self.guardrails_entrada = guardrails_entrada
        self.guardrails_saida = guardrails_saida
        # Minimização no envio ao modelo conversacional (§6). Desligada por padrão: a
        # ativação depende da comparação com a linha de base (MINIMIZAR_GROQ=1 em produção).
        self.minimizar = minimizar
        self.chamadas_agente = 0  # observável nos testes de aceite

    # ------------------------------------------------------------------ entrada pública
    def __call__(self, contexto: t.Contexto, mensagem: str) -> t.ResultadoTurno:
        inicio = time.perf_counter()
        meta: dict[str, Any] = {"prompt_id": PROMPT_ID}
        resultado = self._executar(contexto, mensagem, meta)
        duracao_ms = (time.perf_counter() - inicio) * 1000
        meta["estado"] = resultado.estado
        meta["efeitos_qtd"] = len(resultado.efeitos)
        meta["conversa_encerrada"] = resultado.conversa_encerrada
        if self._telemetria is not None:
            try:
                self._telemetria.registrar(
                    servico="api",
                    tipo="turno",
                    duracao_ms=duracao_ms,
                    sucesso=(resultado.codigo is None and resultado.estado is not None),
                    request_id=contexto.request_id,
                    codigo_erro=resultado.codigo,
                    dados=meta,
                )
            except Exception:  # noqa: BLE001 - best-effort
                pass
        _LOG.info("turno=%s request=%s estado=%s codigo=%s efeitos=%d duracao_ms=%.0f prompt=%s",
                  contexto.turno_id, contexto.request_id, resultado.estado, resultado.codigo,
                  len(resultado.efeitos), duracao_ms, PROMPT_ID)
        return resultado

    def reconciliar(self, contexto: t.Contexto, turno: t.Turno) -> t.ResultadoTurno:
        """Verifica as escritas incertas do turno pelo mesmo ID e devolve o desfecho final.

        Não chama o modelo nem as ferramentas de novo (§2): usa as ações já admitidas.
        """
        recibo = turno.recibo or {}
        abandonado = bool(recibo.get("abandonado", False))
        efeitos = [_efeito(e) for e in recibo.get("efeitos", [])]
        vistos = {e.acao_id for e in efeitos if e.acao_id}
        acoes = list(self.acoes.do_turno(turno.id))
        if abandonado:
            for acao in acoes:
                if acao.estado == "confirmado" and "efeito" in acao.payload:
                    ef = _efeito(acao.payload["efeito"])
                    if not ef.acao_id or ef.acao_id not in vistos:
                        efeitos.append(ef)
                        if ef.acao_id:
                            vistos.add(ef.acao_id)
        perdida = False
        for acao in acoes:
            if acao.estado != "incerto":
                continue
            try:
                gravado = self.momentos.obter(contexto.diario_id, acao.alvo_id)
            except Exception:  # noqa: BLE001 - continua incerto
                return t.ResultadoTurno(estado=None, resposta="" if abandonado else recibo.get("resposta", ""),
                                        efeitos=tuple(efeitos), codigo="turno_em_reconciliacao")
            if gravado is None:
                self.acoes.marcar(acao.id, "pendente")
                perdida = True
                continue
            self.acoes.marcar(acao.id, "confirmado", gravado.revisao)
            ef = _efeito(acao.payload["efeito"])
            if not abandonado or not ef.acao_id or ef.acao_id not in vistos:
                efeitos.append(ef)
                if ef.acao_id:
                    vistos.add(ef.acao_id)
        if perdida or abandonado:
            return t.ResultadoTurno(estado=None, efeitos=tuple(efeitos), codigo="turno_falhou")
        return t.ResultadoTurno(estado="respondido", resposta=recibo.get("resposta", ""),
                                efeitos=tuple(efeitos))

    # ------------------------------------------------------------------ fluxo do turno
    def _executar(self, ctx: t.Contexto, mensagem: str, meta: dict[str, Any]) -> t.ResultadoTurno:
        # 1. Triagem de risco (JEV). Falha técnica nunca libera.
        t0 = time.perf_counter()
        decisao = self._avaliar(lambda: self.triagem.avaliar(mensagem))
        meta["latencia_triagem_ms"] = (time.perf_counter() - t0) * 1000
        meta["triagem_resultado"] = decisao
        if decisao != "liberado":
            meta["origem_risco"] = "triagem_inicial"
            return _interrupcao(decisao)

        # 2. Reforço determinístico de crise. Erro no reforço = indisponibilidade.
        try:
            crise = self.reforco_crise(mensagem)
        except Exception:  # noqa: BLE001
            meta["origem_risco"] = "reforco_crise"
            return _interrupcao("indisponivel")
        if crise:
            meta["origem_risco"] = "reforco_crise"
            return _interrupcao("alerta")

        # 3. Guardrails de entrada: texto fixo sem chamar o agente.
        try:
            entrada = self.guardrails_entrada(mensagem)
        except Exception:  # noqa: BLE001
            return t.ResultadoTurno(estado=None, codigo="turno_falhou")
        meta["guardrail_entrada_regra"] = getattr(entrada, "regra", None)
        if entrada.texto_fixo:
            return t.ResultadoTurno(estado="respondido", resposta=entrada.texto_fixo)

        # 4. Contexto autorizado e 5. execução do agente.
        try:
            falas, coletor, candidata, checklist = self._rodar_agente(ctx, mensagem, tuple(entrada.instrucoes), meta)
        except _FalhaTecnica:
            return t.ResultadoTurno(estado=None, codigo="turno_falhou")

        # 6. Escalada tardia: descarta propostas e confirma o sinal pela política de triagem.
        if coletor.risco_sinalizado:
            t_esc = time.perf_counter()
            confirmada = self._avaliar(lambda: self.triagem.avaliar_contexto(falas, mensagem))
            meta["latencia_triagem_ms"] = meta.get("latencia_triagem_ms", 0.0) + (time.perf_counter() - t_esc) * 1000
            meta["triagem_resultado"] = "alerta" if confirmada == "alerta" else "indisponivel"
            meta["origem_risco"] = "escalada_tardia"
            return _interrupcao("alerta" if confirmada == "alerta" else "indisponivel")

        candidata_limitada = limitar_uma_pergunta(
            candidata,
            encerrar=checklist.encerrar,
            proximo_step=checklist.proximo_step,
            pergunta_sugerida=checklist.pergunta_sugerida,
        )
        meta["step_checkin"] = checklist.proximo_step
        meta["trava_checkin_acionada"] = candidata_limitada != candidata
        candidata = candidata_limitada

        # 7. Guardrails de saída sobre a resposta candidata inteira.
        try:
            saida_gr = self.guardrails_saida(candidata, mensagem)
            texto = saida_gr.texto
        except Exception:  # noqa: BLE001
            return t.ResultadoTurno(estado=None, codigo="turno_falhou")
        meta["guardrail_saida_regra"] = getattr(saida_gr, "regra", None)

        # 8. Confirmação dos efeitos elegíveis.
        efeitos, incerto, falhou = self._confirmar(ctx, coletor, meta)
        if incerto:
            return t.ResultadoTurno(estado=None, resposta=texto, efeitos=tuple(efeitos),
                                    codigo="turno_em_reconciliacao")
        if falhou:
            return t.ResultadoTurno(estado=None, efeitos=tuple(efeitos), codigo="turno_falhou")
        return t.ResultadoTurno(
            estado="respondido", resposta=texto, efeitos=tuple(efeitos), conversa_encerrada=checklist.encerrar
        )

    def _rodar_agente(self, ctx: t.Contexto, mensagem: str, instrucoes: tuple[str, ...], meta: dict[str, Any]):
        try:
            historico = self._historico(ctx)
            memorias = self._memorias(ctx)
        except Exception as erro:  # noqa: BLE001
            _LOG.warning("turno=%s contexto_indisponivel=%s", ctx.turno_id, type(erro).__name__)
            raise _FalhaTecnica from erro

        coletor = Coletor()
        minimizador = Minimizador() if self.minimizar else None
        checklist = avaliar_checklist(historico, mensagem, memorias)
        diretriz = montar_diretriz_checkin(checklist)
        contexto = ContextoAssistente(
            usuario_id=ctx.usuario_id, diario_id=ctx.diario_id, turno_id=ctx.turno_id or "",
            request_id=ctx.request_id, data_local=ctx.data_local, fala=mensagem,
            memorias=tuple(memorias), instrucoes=instrucoes, coletor=coletor,
            trechos=_trechos(mensagem) if minimizador else {}, minimizador=minimizador,
            diretriz_checkin=diretriz,
            prazo=time.monotonic() + self.limites.prazo_turno_segundos,
        )
        entrada = [HumanMessage(m.texto) if m.papel == "usuario" else AIMessage(m.texto) for m in historico]
        entrada.append(HumanMessage(mensagem))
        self.chamadas_agente += 1
        candidatos = (self._modelo, *self._modelos_fallback)
        saida = None
        erros_fallback: list[str] = []
        t_llm = time.perf_counter()
        for indice, candidato in enumerate(candidatos):
            if indice > 0:
                coletor = Coletor()
                contexto = ContextoAssistente(
                    usuario_id=ctx.usuario_id, diario_id=ctx.diario_id, turno_id=ctx.turno_id or "",
                    request_id=ctx.request_id, data_local=ctx.data_local, fala=mensagem,
                    memorias=tuple(memorias), instrucoes=instrucoes, coletor=coletor,
                    trechos=_trechos(mensagem) if minimizador else {}, minimizador=minimizador,
                    diretriz_checkin=diretriz,
                    prazo=time.monotonic() + self.limites.prazo_turno_segundos,
                )
            try:
                modelo = candidato if hasattr(candidato, "invoke") else candidato()
                saida = criar_assistente(modelo, self.servicos, self.limites).invoke(
                    {"messages": entrada}, context=contexto
                )
                meta["modelo_usado"] = (
                    self._nomes_modelos[indice]
                    if indice < len(self._nomes_modelos)
                    else (getattr(modelo, "model_name", None) or getattr(modelo, "model", None) or type(modelo).__name__)
                )
                meta["usou_fallback"] = indice > 0
                meta["tentativas_modelo"] = indice + 1
                meta["erros_fallback"] = erros_fallback
                break
            except ModelCallLimitExceededError as erro:
                if not coletor.risco_sinalizado:  # o sinal de risco vale mesmo com o limite esgotado
                    _LOG.warning("turno=%s limite_de_execucao", ctx.turno_id)
                    meta["tentativas_modelo"] = indice + 1
                    meta["erros_fallback"] = erros_fallback
                    meta["latencia_llm_ms"] = (time.perf_counter() - t_llm) * 1000
                    raise _FalhaTecnica from erro
                saida = {"messages": []}
                break
            except Exception as erro:  # noqa: BLE001
                if type(erro).__name__ in ("RateLimitError", "NotFoundError", "APITimeoutError") and indice + 1 < len(candidatos):
                    _LOG.warning("turno=%s fallback_modelo=%d", ctx.turno_id, indice + 1)
                    erros_fallback.append(type(erro).__name__)
                    continue
                _LOG.warning("turno=%s agente_falhou=%s", ctx.turno_id, type(erro).__name__)
                meta["tentativas_modelo"] = indice + 1
                meta["erros_fallback"] = erros_fallback
                meta["latencia_llm_ms"] = (time.perf_counter() - t_llm) * 1000
                raise _FalhaTecnica from erro
        meta["latencia_llm_ms"] = (time.perf_counter() - t_llm) * 1000
        assert saida is not None

        mensagens_saida = saida.get("messages", [])
        tokens_in = tokens_out = tokens_tot = 0
        ferramentas: list[str] = []
        for msg in mensagens_saida:
            if isinstance(msg, AIMessage):
                uso = getattr(msg, "usage_metadata", None) or {}
                tokens_in += int(uso.get("input_tokens") or 0)
                tokens_out += int(uso.get("output_tokens") or 0)
                tokens_tot += int(uso.get("total_tokens") or 0)
                for tc in getattr(msg, "tool_calls", None) or []:
                    if isinstance(tc, dict) and tc.get("name"):
                        ferramentas.append(str(tc["name"]))
        meta["tokens_entrada"] = tokens_in
        meta["tokens_saida"] = tokens_out
        meta["tokens_total"] = tokens_tot
        meta["ferramentas_chamadas"] = ferramentas

        candidata = _texto_final(mensagens_saida)
        if not coletor.risco_sinalizado and not candidata:
            raise _FalhaTecnica
        if minimizador is not None:
            # A resposta é validada no backend com os nomes do contexto autorizado.
            candidata = minimizador.resolver(candidata)
        falas = [m.texto for m in historico if m.papel == "usuario"]
        return falas, coletor, candidata, checklist

    def _historico(self, ctx: t.Contexto) -> list[t.Mensagem]:
        """Últimas mensagens visíveis já validadas da conversa (limite configurável)."""
        if not ctx.conversa_id:
            return []
        return self.chat.ultimas_mensagens(ctx.conversa_id, self.limites.mensagens_recentes)

    def _memorias(self, ctx: t.Contexto) -> list[t.MemoriaPerfil]:
        """Itens ativos do Perfil: prioritários e onboarding primeiro, depois os mais recentes (§1)."""
        ativos = list(self.perfil.listar(ctx.usuario_id, "ativo"))
        ativos.sort(
            key=lambda m: (not m.prioritario, m.origem != "onboarding", -(m.atualizado_em or date.min).toordinal())
        )
        return ativos[: self.limites.memorias_perfil]

    # ------------------------------------------------------------------ efeitos
    def _confirmar(self, ctx: t.Contexto, coletor: Coletor, meta: dict[str, Any]) -> tuple[list[t.Efeito], bool, bool]:
        efeitos: list[t.Efeito] = []
        incerto = falhou = False
        data_registro = ctx.data_local or datetime.now(timezone.utc).date()

        for proposta in coletor.momentos:
            efeito, estado = self._confirmar_momento(ctx, proposta, data_registro, meta)
            if estado == "confirmado":
                efeitos.append(efeito)
            elif estado == "incerto":
                incerto = True
            else:
                falhou = True  # uma falha não desfaz outra ação já confirmada

        if coletor.memorias:
            try:
                ativos = list(self.perfil.listar(ctx.usuario_id, "ativo"))
            except Exception:  # noqa: BLE001
                return efeitos, incerto, True
            for proposta_mem in coletor.memorias:
                try:
                    efeito = self._confirmar_memoria(ctx, proposta_mem, ativos)
                except Exception as erro:  # noqa: BLE001
                    _LOG.warning("turno=%s perfil_falhou=%s", ctx.turno_id, type(erro).__name__)
                    falhou = True
                    continue
                if efeito is not None:
                    efeitos.append(efeito)
        return efeitos, incerto, falhou

    def _confirmar_momento(self, ctx: t.Contexto, proposta: PropostaMomento, data_registro: date, meta: dict[str, Any]):
        t_cls = time.perf_counter()
        estado_cls, emocoes = self._classificar(proposta.trecho_original)
        meta["latencia_classificacao_ms"] = meta.get("latencia_classificacao_ms", 0.0) + (time.perf_counter() - t_cls) * 1000
        momento = t.Momento(
            id=proposta.momento_id, diario_id=ctx.diario_id, revisao=1, resumo=proposta.resumo,
            trecho_original=proposta.trecho_original, categoria=proposta.categoria,  # type: ignore[arg-type]
            envolve_conflito=proposta.envolve_conflito,
            data_do_acontecimento=proposta.data_do_acontecimento, data_do_registro=data_registro,
            dia_ordinal=proposta.data_do_acontecimento.toordinal() if proposta.data_do_acontecimento else 0,
            estado_classificacao=estado_cls, emocoes=emocoes,
        )
        previsto = t.Efeito(
            acao_id=proposta.acao_id, tipo="momento_criado", recurso_id=momento.id, resumo=momento.resumo,
            data_do_acontecimento=momento.data_do_acontecimento, data_do_registro=data_registro,
            classificacao=estado_cls, desfazivel=True,
        )
        acao = t.Acao(
            id=proposta.acao_id, usuario_id=ctx.usuario_id, diario_id=ctx.diario_id, turno_id=ctx.turno_id,
            dominio="momentos", operacao="criar", alvo_id=momento.id, payload={"efeito": asdict(previsto)},
        )
        if self._escrita_momentos is not None:
            try:
                efeito = self._escrita_momentos.criar(acao, momento)
                return efeito, "confirmado"
            except Exception as erro:  # noqa: BLE001 - commit pode ter acontecido antes da falha
                _LOG.warning("turno=%s acao=%s escrita_postgres=%s", ctx.turno_id, proposta.acao_id,
                             type(erro).__name__)
            try:
                persistida = self.acoes.obter(ctx.usuario_id, proposta.acao_id)
            except Exception:  # noqa: BLE001
                return previsto, "incerto"
            if persistida is None:
                return previsto, "falhou"
            if persistida.estado == "confirmado":
                return previsto, "confirmado"
            return previsto, "incerto"
        # A ação nasce pendente, com ID estável, antes da escrita no ChromaDB (§2).
        self.acoes.registrar(acao)
        try:
            efeito = replace(self.momentos.criar(momento), acao_id=proposta.acao_id)
            self.acoes.marcar(proposta.acao_id, "confirmado", 1, {"efeito": asdict(efeito)})
            return efeito, "confirmado"
        except Exception as erro:  # noqa: BLE001 - a escrita pode ter acontecido
            _LOG.warning("turno=%s acao=%s gravacao_sem_confirmacao=%s", ctx.turno_id, proposta.acao_id,
                         type(erro).__name__)
        try:
            gravado = self.momentos.obter(ctx.diario_id, momento.id)
        except Exception:  # noqa: BLE001
            self.acoes.marcar(proposta.acao_id, "incerto")
            return previsto, "incerto"
        if gravado is None:
            return previsto, "falhou"
        self.acoes.marcar(proposta.acao_id, "confirmado", gravado.revisao)
        return previsto, "confirmado"

    def _confirmar_memoria(self, ctx: t.Contexto, proposta: PropostaMemoria,
                           ativos: list[t.MemoriaPerfil]) -> t.Efeito | None:
        """Curadoria (§1): repetição não grava; correção usa o mesmo item e a revisão."""
        if any(_mesmo_assunto(m.texto, proposta.texto) for m in ativos):
            return None  # sem_alteracao: preserva o ID existente
        with self._transacao_perfil() as (perfil, acoes):
            if proposta.memoria_id is not None:
                atual = next((m for m in ativos if m.id == proposta.memoria_id), None)
                if atual is None or atual.revisao != proposta.revisao_esperada:
                    return None  # requer_esclarecimento: Perfil anterior preservado
                novo = perfil.editar(ctx.usuario_id, atual.id, atual.revisao,
                                     {"texto": proposta.texto, "declarado_em": proposta.declarado_em})
                tipo: t.TipoEfeito = "memoria_perfil_atualizada"
                operacao: t.OperacaoAcao = "atualizar"
                payload = {"texto_anterior": atual.texto,
                           "declarado_em_anterior": atual.declarado_em.isoformat() if atual.declarado_em else None,
                           "revisao_sincronizacao_anterior": atual.revisao_sincronizacao}
            else:
                novo = perfil.criar(t.MemoriaPerfil(
                    id=proposta.acao_id, usuario_id=ctx.usuario_id, tipo="contexto", texto=proposta.texto,
                    origem="chat", declarado_em=proposta.declarado_em,
                ))
                tipo = "memoria_perfil_criada"
                operacao = "criar"
                payload = {}
            efeito = t.Efeito(acao_id=proposta.acao_id, tipo=tipo, recurso_id=novo.id, resumo=novo.texto,
                              desfazivel=True)
            acoes.registrar(t.Acao(
                id=proposta.acao_id, usuario_id=ctx.usuario_id, diario_id=ctx.diario_id, turno_id=ctx.turno_id,
                dominio="perfil", operacao=operacao, alvo_id=novo.id, revisao_esperada=proposta.revisao_esperada,
                payload={**payload, "efeito": asdict(efeito)},
            ))
            acoes.marcar(proposta.acao_id, "confirmado", novo.revisao)
        ativos.append(novo)
        return efeito

    def _classificar(self, trecho: str) -> tuple[t.EstadoClassificacao, list]:
        try:
            estado, emocoes = self.classificacao.classificar(trecho)
        except Exception:  # noqa: BLE001 - o Momento é salvo com classificação indisponível
            return "indisponivel", []
        return estado, (list(emocoes) if estado == "classificada" else [])

    def _avaliar(self, chamada: Callable[[], t.DecisaoTriagem]) -> t.DecisaoTriagem:
        try:
            decisao = chamada()
        except Exception:  # noqa: BLE001
            return "indisponivel"
        return decisao if decisao in ("liberado", "alerta", "indisponivel") else "indisponivel"


def _interrupcao(decisao: t.DecisaoTriagem) -> t.ResultadoTurno:
    if decisao == "alerta":
        return t.ResultadoTurno(estado="interrompido_por_risco", resposta=ORIENTACAO_RISCO,
                                apoio_proximo_disponivel=True)
    return t.ResultadoTurno(estado="triagem_indisponivel", resposta=ORIENTACAO_INDISPONIVEL)


def _trechos(fala: str) -> dict[str, str]:
    """Referências opacas por frase da fala atual (T1, T2...), válidas só neste turno."""
    frases = [f.strip() for f in re.split(r"(?<=[.!?])\s+", fala) if f.strip()]
    return {f"T{i}": frase for i, frase in enumerate(frases, start=1)}


def _mesmo_assunto(a: str, b: str) -> bool:
    """Equivalência heurística (§1): mesmas palavras, ignorando ordem e maiúsculas."""
    def _chave(t: str) -> tuple[str, ...]:
        return tuple(sorted(re.findall(r"\w+", t.casefold())))
    return _chave(a) == _chave(b)


def _efeito(dados: dict) -> t.Efeito:
    """Efeito a partir do recibo/payload em JSON (datas como texto ISO)."""
    campos = dict(dados)
    for chave in ("data_do_acontecimento", "data_do_registro"):
        valor = campos.get(chave)
        if isinstance(valor, str):
            campos[chave] = date.fromisoformat(valor) if valor not in ("", "None") else None
    return t.Efeito(**campos)


def _texto_final(mensagens: list) -> str:
    if not mensagens:
        return ""
    ultima = mensagens[-1]
    if not isinstance(ultima, AIMessage) or ultima.tool_calls:
        return ""
    conteudo = ultima.content
    if isinstance(conteudo, list):
        conteudo = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in conteudo)
    return str(conteudo).strip()
