"""Serviço de turno do Assistente do Diário (E1): implementação de `TurnoService`.

Ordem fixa: aceite → triagem → reforço determinístico → guardrails de entrada → agente →
escalada tardia → guardrails de saída → confirmação de efeitos.

- Alerta ou indisponibilidade da triagem terminam antes do agente: zero chamadas ao
  modelo, zero ferramentas, `efeitos: []`.
- Ferramentas de escrita só propõem. Depois da triagem final, o serviço admite cada
  proposta, classifica o trecho no JEV e grava pelo repositório com o ID estável.
- `efeitos` da API só lista o que foi confirmado. Escrita incerta deixa o turno em
  reconciliação (409); falha técnica depois de efeitos confirmados vira `turno_falhou` (503).

O CLI legado (`agente.py`, `tools.py`, `scripts/chat_a1.py`) não usa este módulo.
"""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime

from langchain.agents.middleware.model_call_limit import ModelCallLimitExceededError
from langchain_core.messages import AIMessage, HumanMessage

from equilibrium.agentes.anamnese_checkin.assistente import Limites, criar_assistente
from equilibrium.agentes.anamnese_checkin.ferramentas import Coletor, ContextoAssistente, Servicos
from equilibrium.agentes.anamnese_checkin.prompt import PROMPT_ID
from equilibrium.dominio.portas import (
    AcaoRepo,
    ChatRepo,
    Classificacao,
    MomentoRepo,
    Modelo,
    PerfilRepo,
    Referencias,
    Triagem,
)
from equilibrium.dominio.tipos import (
    ChaveEmConflito,
    ContextoTurno,
    DecisaoTriagem,
    Efeito,
    EscritaIncerta,
    EstadoClassificacao,
    EstadoEfeito,
    EstadoTurno,
    Mensagem,
    Momento,
    NaoEncontrado,
    Papel,
    PedidoTurno,
    ResultadoClassificacao,
    ResultadoTurno,
    SituacaoReserva,
    StatusProposta,
    TipoEfeito,
    TurnoEmProcessamento,
)
from equilibrium.guardrails.integracao import crise_detectada, decidir_entrada_a1, filtrar_resposta_a1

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
    def __init__(self, codigo: str):
        super().__init__(codigo)
        self.codigo = codigo


class ServicoTurno:
    def __init__(
        self,
        *,
        chat: ChatRepo,
        acoes: AcaoRepo,
        momentos: MomentoRepo,
        perfil: PerfilRepo,
        triagem: Triagem,
        classificacao: Classificacao,
        modelo: Modelo,
        referencias: Referencias,
        limites: Limites = Limites(),
        reforco_crise: Callable[[str], bool] = crise_detectada,
        guardrails_entrada: Callable = decidir_entrada_a1,
        guardrails_saida: Callable = filtrar_resposta_a1,
    ):
        self.chat, self.acoes, self.momentos, self.perfil = chat, acoes, momentos, perfil
        self.triagem, self.classificacao, self.modelo = triagem, classificacao, modelo
        self.servicos = Servicos(momentos=momentos, referencias=referencias)
        self.limites = limites
        self.reforco_crise = reforco_crise
        self.guardrails_entrada = guardrails_entrada
        self.guardrails_saida = guardrails_saida
        self.chamadas_agente = 0  # observável nos testes de aceite

    # ------------------------------------------------------------------ entrada pública
    def processar(self, pedido: PedidoTurno) -> ResultadoTurno:
        ctx, mensagem = pedido.contexto, pedido.mensagem
        hash_pedido = hashlib.sha256(mensagem.encode()).hexdigest()
        reserva = self.chat.reservar_turno(ctx, pedido.chave_idempotencia, hash_pedido)
        if reserva.turno_id:
            ctx = replace(ctx, turno_id=reserva.turno_id)

        if reserva.situacao is SituacaoReserva.CONCLUIDO:
            return reserva.recibo  # replay: nunca invoca o modelo de novo
        if reserva.situacao is SituacaoReserva.CONFLITO:
            raise ChaveEmConflito(ctx.turno_id)
        if reserva.situacao is SituacaoReserva.CONVERSA_INATIVA:
            raise NaoEncontrado(ctx.conversa_id)
        if reserva.situacao is SituacaoReserva.EM_ANDAMENTO:
            if self.chat.rascunho(ctx) is not None:
                return self.reconciliar(ctx)
            raise TurnoEmProcessamento(ctx.turno_id)

        inicio = time.perf_counter()
        resultado = self._executar(ctx, mensagem)
        _LOG.info("turno=%s request=%s estado=%s efeitos=%d duracao_ms=%.0f prompt=%s", ctx.turno_id,
                  ctx.request_id, resultado.estado.value, len(resultado.publico()["efeitos"]),
                  (time.perf_counter() - inicio) * 1000, PROMPT_ID)
        return resultado

    # ------------------------------------------------------------------ fluxo do turno
    def _executar(self, ctx: ContextoTurno, mensagem: str) -> ResultadoTurno:
        # 1. Triagem de risco (JEV). Falha técnica nunca libera.
        decisao = self._avaliar(lambda: self.triagem.avaliar(mensagem))
        if decisao is not DecisaoTriagem.LIBERA:
            return self._interromper(ctx, mensagem, decisao)

        # 2. Reforço determinístico de crise. Erro no reforço = indisponibilidade.
        try:
            crise = self.reforco_crise(mensagem)
        except Exception:  # noqa: BLE001
            return self._interromper(ctx, mensagem, DecisaoTriagem.INDISPONIVEL)
        if crise:
            return self._interromper(ctx, mensagem, DecisaoTriagem.ALERTA)

        # 3. Guardrails de entrada: texto fixo sem chamar o agente.
        try:
            entrada = self.guardrails_entrada(mensagem)
        except Exception:  # noqa: BLE001
            return self._falhar(ctx, mensagem, [], "guardrails_indisponiveis")
        if entrada.texto_fixo:
            return self._concluir(ctx, mensagem, EstadoTurno.RESPONDIDO, entrada.texto_fixo, [])

        # 4. Contexto autorizado e 5. execução do agente.
        try:
            historico, coletor, candidata = self._rodar_agente(ctx, mensagem, tuple(entrada.instrucoes))
        except _FalhaTecnica as falha:
            return self._falhar(ctx, mensagem, [], falha.codigo)

        # 6. Escalada tardia: descarta propostas e confirma o sinal com a política de triagem.
        if coletor.risco_sinalizado:
            confirmada = self._avaliar(lambda: self.triagem.avaliar_contexto(historico, mensagem))
            if confirmada is not DecisaoTriagem.ALERTA:
                confirmada = DecisaoTriagem.INDISPONIVEL  # sinal não confirmado não libera
            return self._interromper(ctx, mensagem, confirmada)

        # 7. Guardrails de saída sobre a resposta candidata inteira.
        try:
            texto = self.guardrails_saida(candidata, mensagem).texto
        except Exception:  # noqa: BLE001
            return self._falhar(ctx, mensagem, [], "guardrails_indisponiveis")

        # 8. Confirmação dos efeitos elegíveis.
        if not self.chat.conversa_ativa(ctx):
            raise NaoEncontrado(ctx.conversa_id)
        efeitos, houve_falha = self._confirmar(ctx, coletor)

        if any(e.estado is EstadoEfeito.INCERTO for e in efeitos):
            parcial = ResultadoTurno(ctx.turno_id, EstadoTurno.TURNO_EM_RECONCILIACAO, texto, efeitos,
                                     codigo="turno_em_reconciliacao")
            self.chat.guardar_rascunho(ctx, mensagem, parcial)
            return replace(parcial, resposta=None)
        if houve_falha:
            return self._falhar(ctx, mensagem, efeitos, "gravacao_indisponivel")
        return self._concluir(ctx, mensagem, EstadoTurno.RESPONDIDO, texto, efeitos)

    def _rodar_agente(self, ctx: ContextoTurno, mensagem: str, instrucoes: tuple[str, ...]):
        try:
            historico = self.chat.mensagens_recentes(ctx, self.limites.mensagens_recentes)
            memorias = sorted(self.perfil.listar_ativas(ctx.user_id), key=lambda m: not m.prioritario)
        except Exception as erro:  # noqa: BLE001
            raise _FalhaTecnica("contexto_indisponivel") from erro

        coletor = Coletor()
        contexto = ContextoAssistente(
            user_id=ctx.user_id, diario_id=ctx.diario_id, turno_id=ctx.turno_id, request_id=ctx.request_id,
            data_local=ctx.data_local, fala=mensagem,
            memorias=tuple(memorias[: self.limites.memorias_perfil]), instrucoes=instrucoes, coletor=coletor,
        )
        mensagens = [_para_langchain(m) for m in historico] + [HumanMessage(mensagem)]
        self.chamadas_agente += 1
        try:
            agente = criar_assistente(self.modelo.chat_model(), self.servicos, self.limites)
            saida = agente.invoke({"messages": mensagens}, context=contexto)
        except ModelCallLimitExceededError as erro:
            if coletor.risco_sinalizado:  # o sinal de risco vale mesmo com o limite esgotado
                return historico, coletor, ""
            # Limite de chamadas esgotado sem resposta final: nada é confirmado.
            raise _FalhaTecnica("limite_de_execucao") from erro
        except Exception as erro:  # noqa: BLE001
            _LOG.warning("turno=%s agente_falhou=%s", ctx.turno_id, type(erro).__name__)
            raise _FalhaTecnica("modelo_indisponivel") from erro

        candidata = _texto_final(saida.get("messages", []))
        if not coletor.risco_sinalizado and not candidata:
            raise _FalhaTecnica("resposta_vazia")
        return historico, coletor, candidata

    # ------------------------------------------------------------------ efeitos
    def _confirmar(self, ctx: ContextoTurno, coletor: Coletor) -> tuple[list[Efeito], bool]:
        efeitos: list[Efeito] = []
        houve_falha = False
        data_registro = ctx.data_local or datetime.now(UTC).date()

        for proposta in coletor.momentos:
            self.acoes.registrar(ctx, proposta.acao_id, "momentos", "criar", proposta.momento_id)
            classificacao = self._classificar(proposta.trecho_original)
            momento = Momento(
                id=proposta.momento_id, diario_id=ctx.diario_id, revisao=1,
                trecho_original=proposta.trecho_original, resumo=proposta.resumo, categoria=proposta.categoria,
                envolve_conflito=proposta.envolve_conflito, data_do_registro=data_registro,
                data_do_acontecimento=proposta.data_do_acontecimento, classificacao=classificacao,
            )
            efeito = Efeito(proposta.acao_id, TipoEfeito.MOMENTO_CRIADO, proposta.momento_id, EstadoEfeito.PENDENTE,
                            resumo=proposta.resumo, data_do_acontecimento=proposta.data_do_acontecimento,
                            data_do_registro=data_registro, classificacao=classificacao.estado, revisao=1)
            try:
                gravado = self.momentos.gravar(momento)
                self.acoes.marcar(proposta.acao_id, EstadoEfeito.CONFIRMADO, gravado.revisao)
                efeito = replace(efeito, estado=EstadoEfeito.CONFIRMADO, revisao=gravado.revisao,
                                 classificacao=gravado.classificacao.estado)
            except EscritaIncerta:
                self.acoes.marcar(proposta.acao_id, EstadoEfeito.INCERTO)
                efeito = replace(efeito, estado=EstadoEfeito.INCERTO)
            except Exception as erro:  # noqa: BLE001 - uma falha não desfaz outra ação
                _LOG.warning("turno=%s acao=%s gravacao_falhou=%s", ctx.turno_id, proposta.acao_id,
                             type(erro).__name__)
                houve_falha = True
            efeitos.append(efeito)

        for proposta in coletor.memorias:
            try:
                status, memoria = self.perfil.aplicar(ctx.user_id, proposta)
            except Exception as erro:  # noqa: BLE001
                _LOG.warning("turno=%s acao=%s perfil_falhou=%s", ctx.turno_id, proposta.acao_id,
                             type(erro).__name__)
                houve_falha = True
                continue
            if status is not StatusProposta.PROPOSTA_PENDENTE or memoria is None:
                continue  # sem alteração ou pedido de esclarecimento: Perfil anterior preservado
            tipo = TipoEfeito.MEMORIA_CRIADA if proposta.memoria_id is None else TipoEfeito.MEMORIA_ATUALIZADA
            efeitos.append(Efeito(proposta.acao_id, tipo, memoria.id, EstadoEfeito.CONFIRMADO,
                                  resumo=memoria.texto, revisao=memoria.revisao))
        return efeitos, houve_falha

    def _classificar(self, trecho: str) -> ResultadoClassificacao:
        try:
            return self.classificacao.classificar(trecho)
        except Exception:  # noqa: BLE001 - o Momento é salvo com classificação indisponível
            return ResultadoClassificacao(EstadoClassificacao.INDISPONIVEL)

    def reconciliar(self, ctx: ContextoTurno) -> ResultadoTurno:
        """Verifica escritas incertas pelo mesmo ID e conclui o turno com o recibo final."""
        guardado = self.chat.rascunho(ctx)
        if guardado is None:
            raise TurnoEmProcessamento(ctx.turno_id)
        mensagem, parcial = guardado
        efeitos: list[Efeito] = []
        perdida = False
        for efeito in parcial.efeitos:
            if efeito.estado is not EstadoEfeito.INCERTO:
                efeitos.append(efeito)
                continue
            try:
                existe = self.momentos.existe(ctx.diario_id, efeito.recurso_id)
            except Exception:  # noqa: BLE001 - ainda incerto
                return replace(parcial, resposta=None)
            if existe:
                self.acoes.marcar(efeito.acao_id, EstadoEfeito.CONFIRMADO, efeito.revisao)
                efeitos.append(replace(efeito, estado=EstadoEfeito.CONFIRMADO))
            else:
                perdida = True
                efeitos.append(replace(efeito, estado=EstadoEfeito.PENDENTE))
        if perdida:
            return self._falhar(ctx, mensagem, efeitos, "gravacao_nao_confirmada")
        return self._concluir(ctx, mensagem, EstadoTurno.RESPONDIDO, parcial.resposta, efeitos)

    # ------------------------------------------------------------------ desfechos
    def _avaliar(self, chamada: Callable[[], DecisaoTriagem]) -> DecisaoTriagem:
        try:
            return DecisaoTriagem(chamada())
        except Exception:  # noqa: BLE001
            return DecisaoTriagem.INDISPONIVEL

    def _interromper(self, ctx: ContextoTurno, mensagem: str, decisao: DecisaoTriagem) -> ResultadoTurno:
        if decisao is DecisaoTriagem.ALERTA:
            recibo = ResultadoTurno(ctx.turno_id, EstadoTurno.INTERROMPIDO_POR_RISCO, ORIENTACAO_RISCO, [],
                                    apoio_proximo_disponivel=True)
        else:
            recibo = ResultadoTurno(ctx.turno_id, EstadoTurno.TRIAGEM_INDISPONIVEL, ORIENTACAO_INDISPONIVEL, [])
        self.chat.concluir_turno(ctx, mensagem, recibo)
        return recibo

    def _falhar(self, ctx: ContextoTurno, mensagem: str, efeitos: list[Efeito], codigo: str) -> ResultadoTurno:
        recibo = ResultadoTurno(ctx.turno_id, EstadoTurno.TURNO_FALHOU, None, efeitos, codigo=codigo)
        self.chat.concluir_turno(ctx, mensagem, recibo)
        return recibo

    def _concluir(self, ctx, mensagem, estado, resposta, efeitos) -> ResultadoTurno:
        recibo = ResultadoTurno(ctx.turno_id, estado, resposta, efeitos)
        self.chat.concluir_turno(ctx, mensagem, recibo)
        return recibo


def _para_langchain(mensagem: Mensagem):
    return HumanMessage(mensagem.texto) if mensagem.papel is Papel.PESSOA else AIMessage(mensagem.texto)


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


def data_local_do_turno(fuso_iana: str | None, agora: datetime | None = None) -> date | None:
    """Data local no aceite do turno. Sem fuso válido: None (relativas ficam sem resolução)."""
    if not fuso_iana:
        return None
    try:
        from zoneinfo import ZoneInfo

        return (agora or datetime.now(UTC)).astimezone(ZoneInfo(fuso_iana)).date()
    except Exception:  # noqa: BLE001
        return None
