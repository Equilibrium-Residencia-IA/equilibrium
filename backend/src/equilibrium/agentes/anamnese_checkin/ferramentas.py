"""Ferramentas do Assistente do Diário: leituras e escritas-como-proposta.

As escritas (`registrar_momento`, `propor_memoria_perfil`) só validam e anotam uma proposta
pendente no coletor do turno. Quem decide se a proposta vira efeito é o serviço de turno,
depois da triagem final e dos guardrails de saída.

Identidade, diário, turno, fala original e data local chegam pelo `ToolRuntime.context`;
o modelo nunca controla esses campos.
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from langchain.tools import ToolRuntime, tool

from equilibrium.agentes.anamnese_checkin import curadoria
from equilibrium.agentes.anamnese_checkin.datas import resolver_data
from equilibrium.dominio.portas import AcaoRepo, MomentoRepo, Referencias
from equilibrium.dominio.tipos import MemoriaPerfil
from equilibrium.guardrails.integracao import motivo_bloqueio
from equilibrium.privacidade.identificadores import Minimizador
from equilibrium.schema import CATEGORIAS

LIMITE_MOMENTOS = 5
LIMITE_REFERENCIAS = 4
MIN_PALAVRAS_TRECHO = 3

# Status internos das ferramentas (§4 "Contratos das ferramentas do assistente").
StatusProposta = Literal[
    "proposta_pendente", "sem_alteracao", "requer_esclarecimento", "argumentos_invalidos", "indisponivel"
]

# Namespace fixo dos IDs estáveis: o mesmo turno e trecho geram sempre o mesmo ID.
_NAMESPACE_IDS = uuid.UUID("6f1d4c1e-6a3b-4f7e-9c43-0b8f2a0e5d11")


@dataclass(frozen=True)
class PropostaMomento:
    """Registro proposto pelo agente. Só vira Momento depois da admissão pelo serviço."""

    acao_id: str
    momento_id: str
    trecho_original: str  # já validado contra a fala humana do turno
    resumo: str
    categoria: str
    envolve_conflito: bool
    referencia_temporal: str | None
    data_do_acontecimento: date | None


@dataclass(frozen=True)
class PropostaMemoria:
    acao_id: str
    texto: str
    trecho_original: str
    memoria_id: str | None  # None = criação nova
    revisao_esperada: int | None
    declarado_em: date | None


@dataclass
class Coletor:
    """Propostas e sinais acumulados durante uma execução do agente."""

    momentos: list[PropostaMomento] = field(default_factory=list)
    memorias: list[PropostaMemoria] = field(default_factory=list)
    risco_sinalizado: bool = False


@dataclass
class ContextoAssistente:
    """`context_schema` do agente. Montado pelo serviço de turno a partir da identidade autenticada."""

    usuario_id: str
    diario_id: str
    turno_id: str
    request_id: str
    data_local: date | None
    fala: str  # mensagem humana atual: única fonte aceita para novos registros
    memorias: tuple[MemoriaPerfil, ...] = ()
    perfil_indisponivel: bool = False  # o Perfil não pôde ser lido neste turno: escritas devolvem `indisponivel`
    instrucoes: tuple[str, ...] = ()  # anotações dos guardrails de entrada (minimização, burla)
    # Com minimização ligada, o provedor só vê texto tratado e o modelo cita a fala por
    # `referencia_trecho`; marcadores em campos derivados são resolvidos antes de salvar.
    minimizador: Minimizador | None = None
    prazo: float | None = None  # time.monotonic() limite do turno
    trechos: dict[str, str] = field(default_factory=dict)  # referencia_trecho -> trecho (texto tratado)
    roteiro: str = ""  # instrução da etapa do check-in (não contém a pergunta nem texto do Perfil)
    coletor: Coletor = field(default_factory=Coletor)


@dataclass(frozen=True)
class Servicos:
    momentos: MomentoRepo
    referencias: Referencias
    acoes: AcaoRepo | None = None  # esconde Momentos com escrita ainda não confirmada


# --------------------------------------------------------------------------- validação de origem
def _palavras(texto: str) -> list[str]:
    return re.findall(r"\w+", texto.casefold())


def _contido(trecho: str, fala: str) -> bool:
    """O trecho aparece, palavra por palavra e em sequência, dentro da fala."""
    t, f = _palavras(trecho), _palavras(fala)
    return bool(t) and any(f[i:i + len(t)] == t for i in range(len(f) - len(t) + 1))


def _resolver_trecho(ctx: ContextoAssistente, trecho_original: str | None,
                     referencia_trecho: str | None) -> tuple[str | None, str | None]:
    """(trecho validado, motivo do erro). Exatamente um dos dois argumentos é aceito."""
    if bool(trecho_original) == bool(referencia_trecho):
        return None, "informe exatamente um entre trecho_original e referencia_trecho"
    if ctx.minimizador is not None and trecho_original:
        return None, "com texto tratado, use referencia_trecho (ex.: T1) em vez de copiar a fala"
    if referencia_trecho:
        trecho = ctx.trechos.get(referencia_trecho)
        if trecho is None:
            return None, "referencia_trecho desconhecida neste turno"
    else:
        trecho = trecho_original.strip()
    if len(_palavras(trecho)) < MIN_PALAVRAS_TRECHO:
        return None, "trecho curto demais para sustentar um registro"
    if not _contido(trecho, ctx.fala):
        return None, "o trecho precisa vir da fala atual da pessoa"
    return trecho, None


def _derivado(ctx: ContextoAssistente, texto: str) -> str | None:
    """Campo escrito pelo modelo (resumo, memória). Com minimização, só aceita marcadores
    emitidos neste turno e devolve o texto com os originais; None se inválido."""
    if ctx.minimizador is None:
        return texto
    if not ctx.minimizador.marcadores_validos(texto):
        return None
    return ctx.minimizador.resolver(texto)


def _id(tipo: str, *partes: str) -> str:
    """UUID estável (v5): retries do mesmo turno reutilizam o mesmo ID (§2)."""
    return str(uuid.uuid5(_NAMESPACE_IDS, "|".join((tipo, *partes))))


def _json(dados: dict[str, Any]) -> str:
    return json.dumps(dados, ensure_ascii=False, default=str)


def _invalido(motivo: str) -> str:
    return _json({"status": "argumentos_invalidos", "motivo": motivo})


# --------------------------------------------------------------------------- ferramentas
def criar_ferramentas(servicos: Servicos) -> list:
    """Ferramentas ligadas aos serviços de leitura. Escritas só geram propostas."""

    @tool
    def registrar_momento(
        resumo: str,
        categoria: str,
        envolve_conflito: bool,
        runtime: ToolRuntime[ContextoAssistente],
        trecho_original: str | None = None,
        referencia_trecho: str | None = None,
        referencia_temporal: str | None = None,
    ) -> str:
        """Propõe registrar uma experiência vivida e narrada pela pessoa como Momento.

        Use um chamado por acontecimento distinto. `trecho_original` copia exatamente a parte
        da fala atual que narra o acontecimento. `categoria` é uma de: trabalho_estudos,
        relacoes, corpo_saude, rotina_lazer, outro. `referencia_temporal` é a expressão de
        tempo presente no trecho (ex.: "ontem", "mês passado"), sem converter para data.
        """
        ctx = runtime.context
        trecho, erro = _resolver_trecho(ctx, trecho_original, referencia_trecho)
        if erro:
            return _invalido(erro)
        if categoria not in CATEGORIAS:
            return _invalido(f"categoria deve ser uma de: {', '.join(CATEGORIAS)}")
        if not resumo.strip():
            return _invalido("resumo vazio")
        resumo = _derivado(ctx, resumo)
        if resumo is None:
            return _invalido("o resumo usa marcadores que não vieram deste turno")
        if referencia_temporal and not _contido(referencia_temporal, trecho):
            return _invalido("referencia_temporal precisa aparecer no trecho")

        chave = " ".join(_palavras(trecho))
        acao_id = _id("acao-momento", ctx.turno_id, chave)
        for anterior in ctx.coletor.momentos:
            if anterior.acao_id == acao_id:
                return _json({"status": "sem_alteracao", "acao_id": acao_id})

        data = resolver_data(referencia_temporal, ctx.data_local)
        ctx.coletor.momentos.append(PropostaMomento(
            acao_id=acao_id,
            momento_id=_id("momento", ctx.turno_id, chave),
            trecho_original=trecho,
            resumo=resumo.strip(),
            categoria=categoria,  # type: ignore[arg-type]
            envolve_conflito=bool(envolve_conflito),
            referencia_temporal=referencia_temporal,
            data_do_acontecimento=data,
        ))
        return _json({
            "status": "proposta_pendente",
            "acao_id": acao_id,
            "data_do_acontecimento": data.isoformat() if data else None,
            "aviso": "proposta pendente: a confirmação vem dos efeitos da API",
        })

    @tool
    def buscar_momentos(
        consulta: str,
        runtime: ToolRuntime[ContextoAssistente],
        inicio: date | None = None,
        fim: date | None = None,
        categoria: str | None = None,
    ) -> str:
        """Busca por significado nos Momentos já registrados no diário da pessoa.

        Retorna uma seleção, não a lista completa. Datas em YYYY-MM-DD.
        """
        ctx = runtime.context
        if categoria is not None and categoria not in CATEGORIAS:
            return _json({"status": "argumentos_invalidos", "motivo": "categoria desconhecida"})
        try:
            itens = servicos.momentos.buscar_semantico(ctx.diario_id, consulta, inicio, fim, categoria)
        except Exception:  # noqa: BLE001 - falha explícita, nunca "diário vazio" (§13)
            return _json({"status": "indisponivel"})
        itens = list(itens)
        if servicos.acoes is not None:
            try:
                incertos = servicos.acoes.estado_diario(ctx.diario_id).pendentes
            except Exception:  # noqa: BLE001 - sem saber o estado das escritas, não afirma nada
                return _json({"status": "indisponivel"})
            itens = [m for m in itens if m.id not in incertos]
        itens = itens[:LIMITE_MOMENTOS]
        if not itens:
            return _json({"status": "sem_resultados"})
        return _json({
            "status": "ok",
            "aviso": "seleção por significado; a lista completa fica na consulta por período",
            "momentos": [
                {"id": m.id, "resumo": m.resumo, "categoria": m.categoria,
                 "rotulos": [e.get("rotulo") for e in m.emocoes],
                 "data_do_acontecimento": m.data_do_acontecimento.isoformat() if m.data_do_acontecimento else None}
                for m in itens
            ],
        })

    @tool
    def consultar_referencias(pergunta: str) -> str:
        """Pesquisa o corpus de referências sobre emoções e bem-estar. Cite a fonte retornada."""
        try:
            status, trechos = servicos.referencias.buscar(pergunta, LIMITE_REFERENCIAS)
        except Exception:  # noqa: BLE001
            status, trechos = "indisponivel", []
        if status != "ok":
            return _json({"status": status})
        return _json({
            "status": status,
            "trechos": [
                {"texto": t.texto, "titulo": t.titulo, "fonte": t.fonte_id, "secao": t.secao,
                 "limitacao": t.limitacao}
                for t in trechos
            ],
        })

    @tool
    def propor_memoria_perfil(
        texto: str,
        runtime: ToolRuntime[ContextoAssistente],
        trecho_original: str | None = None,
        referencia_trecho: str | None = None,
        memoria_id: str | None = None,
    ) -> str:
        """Propõe guardar no Perfil algo declarado pela pessoa que ajuda em outras conversas.

        Ex.: nome de preferência, pessoas importantes, contexto de vida. Uma experiência
        pontual pertence aos Momentos. Para corrigir um item, informe o `memoria_id`
        mostrado no Perfil autorizado.
        """
        ctx = runtime.context
        trecho, erro = _resolver_trecho(ctx, trecho_original, referencia_trecho)
        if erro:
            return _invalido(erro)
        if not texto.strip():
            return _invalido("texto vazio")
        if ctx.perfil_indisponivel:
            return _json({"status": "indisponivel"})
        texto = _derivado(ctx, texto)
        if texto is None:
            return _invalido("o texto usa marcadores que não vieram deste turno")
        if motivo_bloqueio("perfil", texto):
            return _invalido("texto fora da política do Perfil")

        revisao = None
        if memoria_id is not None:
            atual = next((m for m in ctx.memorias if m.id == memoria_id), None)
            if atual is None:  # erro genérico: não revela se o ID existe em outra conta
                return _invalido("memoria_id não encontrado no Perfil autorizado")
            revisao = atual.revisao

        veredito, parecido = curadoria.comparar(texto, ctx.memorias)
        if veredito == "equivalente":
            return _json({"status": "sem_alteracao", "memoria_id": parecido.id})
        if veredito == "ambigua" and memoria_id is None:
            # Mesmo assunto, conteúdo diferente: possível correção. O Perfil não muda sem a pessoa decidir.
            return _json({
                "status": "requer_esclarecimento", "memoria_id": parecido.id,
                "aviso": "pergunte qual informação vale; para corrigir, proponha de novo com este memoria_id",
            })

        acao_id = _id("acao-perfil", ctx.turno_id, memoria_id or "", " ".join(_palavras(texto)))
        for anterior in ctx.coletor.memorias:
            if anterior.acao_id == acao_id:
                return _json({"status": "sem_alteracao", "acao_id": acao_id})

        ctx.coletor.memorias.append(PropostaMemoria(
            acao_id=acao_id,
            texto=texto.strip(),
            trecho_original=trecho,
            memoria_id=memoria_id,
            revisao_esperada=revisao,
            declarado_em=ctx.data_local,
        ))
        return _json({
            "status": "proposta_pendente",
            "acao_id": acao_id,
            "aviso": "proposta pendente: a confirmação vem dos efeitos da API",
        })

    @tool(return_direct=True)
    def sinalizar_risco(runtime: ToolRuntime[ContextoAssistente]) -> str:
        """Chame quando o contexto indicar risco para a pessoa ou para terceiros. Encerra a geração."""
        runtime.context.coletor.risco_sinalizado = True
        return _json({"status": "risco_sinalizado"})

    return [registrar_momento, buscar_momentos, consultar_referencias, propor_memoria_perfil, sinalizar_risco]
