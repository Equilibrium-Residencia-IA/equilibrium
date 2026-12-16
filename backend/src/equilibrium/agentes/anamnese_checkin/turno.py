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
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import date, datetime, timezone

from langchain.agents.middleware.model_call_limit import ModelCallLimitExceededError
from langchain_core.messages import AIMessage, HumanMessage

from equilibrium.agentes.anamnese_checkin import curadoria
from equilibrium.agentes.anamnese_checkin.assistente import Limites, criar_assistente
from equilibrium.agentes.anamnese_checkin.ferramentas import (
    Coletor,
    ContextoAssistente,
    PropostaMemoria,
    PropostaMomento,
    Servicos,
)
from equilibrium.agentes.anamnese_checkin import roteiro as roteiro_mod
from equilibrium.agentes.anamnese_checkin.prompt import PROMPT_ID
from equilibrium.agentes.anamnese_checkin.roteiro import Passo, Roteiro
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
from equilibrium.bordas.logs import evento
from equilibrium.rastreabilidade import manifesto, telemetria

_LOG = logging.getLogger("equilibrium.turno")

# Mesmos textos do safeguard do CLI (jev/safeguard.py). Mudança de texto = revisão de política.
_ORIENTACAO_AJUDA = (
    "No Brasil, se houver perigo imediato ou alguém já se feriu, ligue 192 (SAMU) ou procure "
    "uma UPA ou pronto-socorro. Se puder, chame alguém de confiança para ajudar. Para "
    "acompanhamento, procure uma UBS ou um CAPS."
)
ORIENTACAO_RISCO = "Vou interromper o diário por agora. Você merece apoio neste momento. " + _ORIENTACAO_AJUDA
ORIENTACAO_INDISPONIVEL = "A triagem está indisponível. O diário foi interrompido por agora. " + _ORIENTACAO_AJUDA


# Quantas mensagens recentes o roteiro lê para saber em que etapa está (5 etapas = 10 mensagens; sobra margem).
_JANELA_DO_ROTEIRO = 40


class _FalhaTecnica(Exception):
    pass


def desidentificacao_politica() -> str:
    from equilibrium.privacidade import politica

    return politica.carregar().versao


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
        limites: Limites = Limites(),
        reforco_crise: Callable[[str], bool] = crise_detectada,
        guardrails_entrada: Callable = decidir_entrada_a1,
        guardrails_saida: Callable = filtrar_resposta_a1,
        minimizar: bool = False,
        roteiro: Roteiro | None = None,
    ):
        self.chat, self.acoes, self.momentos, self.perfil = chat, acoes, momentos, perfil
        self.triagem, self.classificacao = triagem, classificacao
        self.servicos = Servicos(momentos=momentos, referencias=referencias, acoes=acoes)
        self._modelo = modelo
        self.limites = limites
        self.reforco_crise = reforco_crise
        self.guardrails_entrada = guardrails_entrada
        self.guardrails_saida = guardrails_saida
        # Minimização no envio ao modelo conversacional (§6). Desligada por padrão: a
        # ativação depende da comparação com a linha de base (MINIMIZAR_GROQ=1 em produção).
        self.minimizar = minimizar
        # Roteiro do check-in (5 etapas conduzidas pelo backend). None = conversa livre, como antes.
        self.roteiro = roteiro
        self.chamadas_agente = 0  # observável nos testes de aceite

    # ------------------------------------------------------------------ entrada pública
    def __call__(self, contexto: t.Contexto, mensagem: str) -> t.ResultadoTurno:
        inicio = time.perf_counter()
        with telemetria.fase("turno", turno_id=contexto.turno_id, request_id=contexto.request_id,
                             manifest_hash=manifesto.do_processo()["manifest_hash"],
                             politica_versao=desidentificacao_politica()) as raiz:
            resultado = self._executar(contexto, mensagem)
            raiz.set("estado", resultado.estado or "sem_estado")
            raiz.set("codigo", resultado.codigo)
            raiz.set("efeitos", len(resultado.efeitos))
        evento(_LOG, "turno.concluido", turno_id=contexto.turno_id, estado=resultado.estado, codigo=resultado.codigo,
               efeitos=len(resultado.efeitos), duracao_ms=round((time.perf_counter() - inicio) * 1000),
               prompt_versao=PROMPT_ID)
        return resultado

    def reconciliar(self, contexto: t.Contexto, turno: t.Turno) -> t.ResultadoTurno:
        """Verifica as escritas incertas do turno pelo mesmo ID e devolve o desfecho final.

        Não chama o modelo nem as ferramentas de novo (§2): usa as ações já admitidas.
        """
        recibo = turno.recibo or {}
        efeitos = [_efeito(e) for e in recibo.get("efeitos", [])]
        # Turno abandonado (o processo caiu antes do recibo): não há resposta entregue. O desfecho é
        # `turno_falhou` com os efeitos já confirmados, e o cliente reenvia com outra chave (§3).
        abandonado = "resposta" not in recibo
        perdida = False
        for acao in self.acoes.do_turno(turno.id):
            if abandonado and acao.estado == "confirmado":
                efeitos.append(_efeito(acao.payload["efeito"]))
                continue
            if acao.estado != "incerto":
                continue
            try:
                gravado = self.momentos.obter(contexto.diario_id, acao.alvo_id)
            except Exception:  # noqa: BLE001 - continua incerto
                return t.ResultadoTurno(estado=None, resposta=recibo.get("resposta", ""),
                                        efeitos=tuple(efeitos), codigo="turno_em_reconciliacao")
            if gravado is None:
                self.acoes.marcar(acao.id, "pendente")
                perdida = True
                continue
            self.acoes.marcar(acao.id, "confirmado", gravado.revisao)
            efeitos.append(_efeito(acao.payload["efeito"]))
        if perdida or abandonado:
            return t.ResultadoTurno(estado=None, efeitos=tuple(efeitos), codigo="turno_falhou")
        return t.ResultadoTurno(estado="respondido", resposta=recibo.get("resposta", ""),
                                efeitos=tuple(efeitos))

    # ------------------------------------------------------------------ fluxo do turno
    def _executar(self, ctx: t.Contexto, mensagem: str) -> t.ResultadoTurno:
        # 1. Triagem de risco (JEV). Falha técnica nunca libera.
        with telemetria.fase("triagem") as sp:
            decisao = self._avaliar(lambda: self.triagem.avaliar(mensagem))
            sp.set("decisao", decisao)
        if decisao != "liberado":
            return _interrupcao(decisao)

        # 2. Reforço determinístico de crise. Erro no reforço = indisponibilidade.
        with telemetria.fase("reforco_crise") as sp:
            try:
                crise = self.reforco_crise(mensagem)
            except Exception:  # noqa: BLE001
                sp.set("decisao", "indisponivel")
                return _interrupcao("indisponivel")
            sp.set("decisao", "alerta" if crise else "liberado")
        if crise:
            return _interrupcao("alerta")

        # 3. Guardrails de entrada: texto fixo sem chamar o agente.
        with telemetria.fase("guardrails_entrada") as sp:
            try:
                entrada = self.guardrails_entrada(mensagem)
            except Exception:  # noqa: BLE001
                sp.set("decisao", "falha")
                return t.ResultadoTurno(estado=None, codigo="turno_falhou")
            sp.set("decisao", "texto_fixo" if entrada.texto_fixo else "liberado")
        if entrada.texto_fixo:
            return t.ResultadoTurno(estado="respondido", resposta=entrada.texto_fixo)

        # 4. Contexto autorizado e 5. execução do agente.
        try:
            falas, coletor, candidata, passo = self._rodar_agente(ctx, mensagem, tuple(entrada.instrucoes))
        except _FalhaTecnica:
            return t.ResultadoTurno(estado=None, codigo="turno_falhou")

        # 6. Escalada tardia: descarta propostas e confirma o sinal pela política de triagem.
        if coletor.risco_sinalizado:
            with telemetria.fase("escalada_tardia") as sp:
                confirmada = self._avaliar(lambda: self.triagem.avaliar_contexto(falas, mensagem))
                sp.set("decisao", confirmada)
            return _interrupcao("alerta" if confirmada == "alerta" else "indisponivel")

        # 7. Guardrails de saída sobre a resposta candidata inteira.
        with telemetria.fase("guardrails_saida") as sp:
            try:
                texto = self.guardrails_saida(candidata, mensagem).texto if candidata else ""  # vazio: só a pergunta do roteiro
            except Exception:  # noqa: BLE001
                sp.set("decisao", "falha")
                return t.ResultadoTurno(estado=None, codigo="turno_falhou")
            sp.set("decisao", "liberado" if texto == candidata else "substituida")
        if passo is not None and texto == candidata:
            # A pergunta do roteiro é do backend (texto fixo por etapa): entra depois dos guardrails, ao pé da letra.
            texto = roteiro_mod.compor(texto, passo)

        # 8. Confirmação dos efeitos elegíveis.
        with telemetria.fase("confirmacao") as sp:
            efeitos, incerto, falhou = self._confirmar(ctx, coletor)
            sp.set("efeitos", len(efeitos))
        if incerto:
            return t.ResultadoTurno(estado=None, resposta=texto, efeitos=tuple(efeitos),
                                    codigo="turno_em_reconciliacao")
        if falhou:
            return t.ResultadoTurno(estado=None, efeitos=tuple(efeitos), codigo="turno_falhou")
        return t.ResultadoTurno(estado="respondido", resposta=texto, efeitos=tuple(efeitos))

    def _passo_do_roteiro(self, ctx: t.Contexto, mensagem: str) -> tuple[Passo | None, str]:
        """Etapa do roteiro neste turno e a instrução ao modelo. Falha de leitura = conversa livre (sem roteiro)."""
        if self.roteiro is None or not ctx.conversa_id:
            return None, ""
        try:
            historico = self.chat.ultimas_mensagens(ctx.conversa_id, _JANELA_DO_ROTEIRO)
            try:
                ativos = list(self.perfil.listar(ctx.usuario_id, "ativo"))
            except Exception:  # noqa: BLE001 - sem Perfil, as perguntas gerais
                ativos = []
            passo = self.roteiro.passo(historico, ativos)
        except Exception as erro:  # noqa: BLE001
            evento(_LOG, "turno.roteiro_indisponivel", nivel=logging.WARNING, turno_id=ctx.turno_id, erro=type(erro).__name__)
            return None, ""
        if roteiro_mod.quer_encerrar(mensagem):
            return None, roteiro_mod.instrucao_para_o_modelo(passo, encerrar=True)
        return passo, roteiro_mod.instrucao_para_o_modelo(passo)

    def _rodar_agente(self, ctx: t.Contexto, mensagem: str, instrucoes: tuple[str, ...]):
        with telemetria.fase("contexto") as sp:
            try:
                historico = self._historico(ctx)
            except Exception as erro:  # noqa: BLE001
                evento(_LOG, "turno.contexto_indisponivel", nivel=logging.WARNING, turno_id=ctx.turno_id, erro=type(erro).__name__)
                raise _FalhaTecnica from erro
            perfil_indisponivel = False
            try:
                memorias = self._memorias(ctx, mensagem)
            except Exception as erro:  # noqa: BLE001 - o turno segue sem Perfil; as escritas dizem `indisponivel` (§4)
                evento(_LOG, "turno.perfil_indisponivel", nivel=logging.WARNING, turno_id=ctx.turno_id, erro=type(erro).__name__)
                memorias, perfil_indisponivel = [], True
            sp.set("estado", "perfil_indisponivel" if perfil_indisponivel else "ok")

        passo, instrucao_roteiro = self._passo_do_roteiro(ctx, mensagem)
        coletor = Coletor()
        minimizador = Minimizador() if self.minimizar else None
        contexto = ContextoAssistente(
            usuario_id=ctx.usuario_id, diario_id=ctx.diario_id, turno_id=ctx.turno_id or "",
            request_id=ctx.request_id, data_local=ctx.data_local, fala=mensagem,
            memorias=tuple(memorias), perfil_indisponivel=perfil_indisponivel, instrucoes=instrucoes, coletor=coletor,
            trechos=_trechos(mensagem) if minimizador else {}, minimizador=minimizador,
            prazo=time.monotonic() + self.limites.prazo_turno_segundos, roteiro=instrucao_roteiro,
        )
        entrada = [HumanMessage(m.texto) if m.papel == "usuario" else AIMessage(m.texto) for m in historico]
        entrada.append(HumanMessage(mensagem))
        self.chamadas_agente += 1
        try:
            with telemetria.fase("agente"):
                modelo = self._modelo if hasattr(self._modelo, "invoke") else self._modelo()
                saida = criar_assistente(modelo, self.servicos, self.limites).invoke({"messages": entrada}, context=contexto)
        except ModelCallLimitExceededError as erro:
            if not coletor.risco_sinalizado:  # o sinal de risco vale mesmo com o limite esgotado
                evento(_LOG, "turno.limite_de_execucao", nivel=logging.WARNING, turno_id=ctx.turno_id)
                _diagnostico_local(erro)
                raise _FalhaTecnica from erro
            saida = {"messages": []}
        except Exception as erro:  # noqa: BLE001
            evento(_LOG, "turno.agente_falhou", nivel=logging.WARNING, turno_id=ctx.turno_id, erro=type(erro).__name__,
                   status=getattr(erro, "status_code", None))
            _diagnostico_local(erro)
            raise _FalhaTecnica from erro

        candidata = _texto_final(saida.get("messages", []))
        if minimizador is not None:  # o modelo só viu marcadores ([PESSOA_1]); quem lê a resposta é a própria pessoa
            candidata = minimizador.resolver(candidata)
        if not coletor.risco_sinalizado and not candidata:
            if passo is None or not passo.pergunta:
                raise _FalhaTecnica
            # Com roteiro, o modelo pode só usar ferramentas e não comentar: a pergunta do roteiro basta.
            evento(_LOG, "turno.sem_comentario_do_modelo", nivel=logging.INFO, turno_id=ctx.turno_id)
        falas = [m.texto for m in historico if m.papel == "usuario"]
        return falas, coletor, candidata, passo

    def _historico(self, ctx: t.Contexto) -> list[t.Mensagem]:
        """Últimas mensagens visíveis já validadas da conversa: uma consulta limitada (§4)."""
        if not ctx.conversa_id:
            return []
        return list(self.chat.ultimas_mensagens(ctx.conversa_id, self.limites.mensagens_recentes))

    def _memorias(self, ctx: t.Contexto, mensagem: str = "") -> list[t.MemoriaPerfil]:
        """Itens ativos do Perfil para o turno: uso geral, depois o que se liga ao assunto da fala,
        com prioridade e data como desempate (§1, regra 5)."""
        ativos = list(self.perfil.listar(ctx.usuario_id, "ativo"))
        return curadoria.selecionar_contexto(ativos, mensagem, self.limites.memorias_perfil)

    # ------------------------------------------------------------------ efeitos
    def _confirmar(self, ctx: t.Contexto, coletor: Coletor) -> tuple[list[t.Efeito], bool, bool]:
        efeitos: list[t.Efeito] = []
        incerto = falhou = False
        data_registro = ctx.data_local or datetime.now(timezone.utc).date()

        for proposta in coletor.momentos:
            efeito, estado = self._confirmar_momento(ctx, proposta, data_registro)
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
            for proposta in coletor.memorias:
                try:
                    efeito = self._confirmar_memoria(ctx, proposta, ativos)
                except Exception as erro:  # noqa: BLE001
                    evento(_LOG, "turno.perfil_falhou", nivel=logging.WARNING, turno_id=ctx.turno_id, erro=type(erro).__name__)
                    falhou = True
                    continue
                if efeito is not None:
                    efeitos.append(efeito)
        return efeitos, incerto, falhou

    def _confirmar_momento(self, ctx: t.Contexto, proposta: PropostaMomento, data_registro: date):
        estado_cls, emocoes = self._classificar(proposta.trecho_original)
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
        # A ação nasce pendente, com ID estável, antes da escrita no ChromaDB (§2).
        self.acoes.registrar(t.Acao(
            id=proposta.acao_id, usuario_id=ctx.usuario_id, diario_id=ctx.diario_id, turno_id=ctx.turno_id,
            dominio="momentos", operacao="criar", alvo_id=momento.id, payload={"efeito": asdict(previsto)},
        ))
        try:
            efeito = replace(self.momentos.criar(momento), acao_id=proposta.acao_id)
            self.acoes.marcar(proposta.acao_id, "confirmado", 1, {"efeito": asdict(efeito)})
            return efeito, "confirmado"
        except Exception as erro:  # noqa: BLE001 - a escrita pode ter acontecido
            evento(_LOG, "turno.gravacao_sem_confirmacao", nivel=logging.WARNING, turno_id=ctx.turno_id, acao_id=proposta.acao_id,
                   erro=type(erro).__name__)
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
        veredito, _parecido = curadoria.comparar(proposta.texto, ativos)
        if veredito == "equivalente":
            return None  # sem_alteracao: preserva o ID existente
        if proposta.memoria_id is None and veredito == "ambigua":
            return None  # requer_esclarecimento: Perfil anterior preservado
        if proposta.memoria_id is not None:
            atual = next((m for m in ativos if m.id == proposta.memoria_id), None)
            if atual is None or atual.revisao != proposta.revisao_esperada:
                return None  # requer_esclarecimento: Perfil anterior preservado
            novo = self.perfil.editar(ctx.usuario_id, atual.id, atual.revisao,
                                      {"texto": proposta.texto, "declarado_em": proposta.declarado_em})
            tipo, operacao = "memoria_perfil_atualizada", "atualizar"
            payload = {"texto_anterior": atual.texto,
                       "declarado_em_anterior": atual.declarado_em.isoformat() if atual.declarado_em else None}
        else:
            novo = self.perfil.criar(t.MemoriaPerfil(
                id=proposta.acao_id, usuario_id=ctx.usuario_id, tipo="contexto", texto=proposta.texto,
                origem="chat", declarado_em=proposta.declarado_em,
            ))
            tipo, operacao, payload = "memoria_perfil_criada", "criar", {}
        efeito = t.Efeito(acao_id=proposta.acao_id, tipo=tipo, recurso_id=novo.id, resumo=novo.texto,
                          desfazivel=True)
        # Perfil é transacional no PostgreSQL: a ação entra já confirmada, com o que o
        # desfazer precisa (revisão efetivada e texto anterior).
        self.acoes.registrar(t.Acao(
            id=proposta.acao_id, usuario_id=ctx.usuario_id, diario_id=ctx.diario_id, turno_id=ctx.turno_id,
            dominio="perfil", operacao=operacao, alvo_id=novo.id, revisao_esperada=proposta.revisao_esperada,
            payload={**payload, "efeito": asdict(efeito)},
        ))
        self.acoes.marcar(proposta.acao_id, "confirmado", novo.revisao)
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


def _efeito(dados: dict) -> t.Efeito:
    """Efeito a partir do recibo/payload em JSON (datas como texto ISO)."""
    campos = dict(dados)
    for chave in ("data_do_acontecimento", "data_do_registro"):
        valor = campos.get(chave)
        if isinstance(valor, str):
            campos[chave] = date.fromisoformat(valor) if valor not in ("", "None") else None
    return t.Efeito(**campos)


def _diagnostico_local(erro: BaseException) -> None:
    """Só no ambiente local: grava o motivo técnico da última falha do agente em `backend/dados/ultimo-erro-turno.txt`
    (tipo, status e a mensagem do provedor, cortada). Ajuda a depurar sem caçar o console; nunca em homologação/produção."""
    import os
    import traceback
    from pathlib import Path

    if os.getenv("ENVIRONMENT", "").strip().lower() != "local":
        return
    try:
        corpo = "".join(traceback.format_exception_only(type(erro), erro))[:600]
        causa = erro.__cause__ or erro.__context__
        if causa is not None:
            corpo += "\ncausa: " + "".join(traceback.format_exception_only(type(causa), causa))[:600]
        destino = Path(__file__).resolve().parents[4] / "dados" / "ultimo-erro-turno.txt"
        destino.parent.mkdir(exist_ok=True)
        destino.write_text(f"{datetime.now(timezone.utc).isoformat()}\n{corpo}", encoding="utf-8")
    except Exception:  # noqa: BLE001 - diagnóstico nunca derruba o turno
        pass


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
