"""Implementações em memória de cada porta, para os testes da Pessoa A e da Pessoa B.

Cada fake tem "botões" para simular falhas (`indisponivel`, `incerto`) e contadores de
chamadas, para verificar regras como "zero chamadas ao agente em turno interrompido".
"""Implementações fake dos ports, para testes de domínio (§2).

Injetadas pelos mesmos contratos; nenhuma toca banco, rede ou arquivo.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field, replace
from datetime import date

from equilibrium.dominio.tipos import (
    ContextoTurno,
    DecisaoTriagem,
    EstadoApoioProximo,
    EstadoClassificacao,
    EstadoEfeito,
    EstadoJob,
    EstadoMemoria,
    EscritaIncerta,
    Indisponivel,
    JobRelatorio,
    MemoriaPerfil,
    Mensagem,
    Momento,
    MomentoResumo,
    NaoEncontrado,
    OrigemMemoria,
    Papel,
    PropostaMemoria,
    Relatorio,
    ReservaTurno,
    ResultadoApoioProximo,
    ResultadoClassificacao,
    ResultadoTurno,
    SituacaoReserva,
    StatusLeitura,
    StatusProposta,
    TrechoReferencia,
)


def _palavras(texto: str) -> set[str]:
    return {p for p in "".join(c.lower() if c.isalnum() else " " for c in texto).split() if len(p) > 2}


# --------------------------------------------------------------------------- ChatRepo
@dataclass
class _Turno:
    turno_id: str
    hash_pedido: str
    recibo: ResultadoTurno | None = None


@dataclass
class ChatRepoFake:
    conversas_ativas: set[str] = field(default_factory=set)
    mensagens: dict[str, list[Mensagem]] = field(default_factory=dict)
    turnos: dict[tuple[str, str], _Turno] = field(default_factory=dict)  # (conversa, chave)
    por_id: dict[str, _Turno] = field(default_factory=dict)
    rascunhos: dict[str, tuple[str, ResultadoTurno]] = field(default_factory=dict)

    def ativar(self, conversa_id: str) -> None:
        self.conversas_ativas.add(conversa_id)

    def reservar_turno(self, contexto: ContextoTurno, chave: str, hash_pedido: str) -> ReservaTurno:
        if contexto.conversa_id not in self.conversas_ativas:
            return ReservaTurno(SituacaoReserva.CONVERSA_INATIVA)
        existente = self.turnos.get((contexto.conversa_id, chave))
        if existente is None:
            turno = _Turno(contexto.turno_id, hash_pedido)
            self.turnos[(contexto.conversa_id, chave)] = turno
            self.por_id[contexto.turno_id] = turno
            return ReservaTurno(SituacaoReserva.NOVO, contexto.turno_id)
        if existente.hash_pedido != hash_pedido:
            return ReservaTurno(SituacaoReserva.CONFLITO, existente.turno_id)
        if existente.recibo is None:
            return ReservaTurno(SituacaoReserva.EM_ANDAMENTO, existente.turno_id)
        return ReservaTurno(SituacaoReserva.CONCLUIDO, existente.turno_id, existente.recibo)

    def conversa_ativa(self, contexto: ContextoTurno) -> bool:
        return contexto.conversa_id in self.conversas_ativas

    def mensagens_recentes(self, contexto: ContextoTurno, limite: int) -> list[Mensagem]:
        return list(self.mensagens.get(contexto.conversa_id, []))[-limite:]

    def concluir_turno(self, contexto: ContextoTurno, mensagem_pessoa: str, recibo: ResultadoTurno) -> None:
        lista = self.mensagens.setdefault(contexto.conversa_id, [])
        lista.append(Mensagem(Papel.PESSOA, mensagem_pessoa, len(lista)))
        if recibo.resposta:
            lista.append(Mensagem(Papel.ASSISTENTE, recibo.resposta, len(lista)))
        turno = self.por_id.get(contexto.turno_id)
        if turno is not None:
            turno.recibo = recibo

    def recibo(self, contexto: ContextoTurno) -> ResultadoTurno | None:
        turno = self.por_id.get(contexto.turno_id)
        return turno.recibo if turno else None

    def guardar_rascunho(self, contexto: ContextoTurno, mensagem_pessoa: str, parcial: ResultadoTurno) -> None:
        self.rascunhos[contexto.turno_id] = (mensagem_pessoa, parcial)

    def rascunho(self, contexto: ContextoTurno) -> tuple[str, ResultadoTurno] | None:
        return self.rascunhos.get(contexto.turno_id)


# --------------------------------------------------------------------------- AcaoRepo
@dataclass
class AcaoRepoFake:
    acoes: dict[str, dict] = field(default_factory=dict)

    def registrar(self, contexto: ContextoTurno, acao_id: str, dominio: str, operacao: str, alvo_id: str) -> None:
        self.acoes.setdefault(acao_id, {
            "turno_id": contexto.turno_id, "dominio": dominio, "operacao": operacao,
            "alvo_id": alvo_id, "estado": EstadoEfeito.PENDENTE, "revisao": None,
        })

    def marcar(self, acao_id: str, estado: EstadoEfeito, revisao: int | None = None) -> None:
        self.acoes[acao_id]["estado"] = estado
        self.acoes[acao_id]["revisao"] = revisao

    def pendentes(self, contexto: ContextoTurno) -> list[tuple[str, str, str]]:
        return [
            (aid, a["dominio"], a["alvo_id"]) for aid, a in self.acoes.items()
            if a["turno_id"] == contexto.turno_id and a["estado"] is not EstadoEfeito.CONFIRMADO
        ]


# --------------------------------------------------------------------------- MomentoRepo
@dataclass
class MomentoRepoFake:
    momentos: dict[str, Momento] = field(default_factory=dict)
    indisponivel: bool = False
    incerto_uma_vez: bool = False  # grava, mas "perde" a confirmação na primeira vez
    gravacoes: int = 0

    def gravar(self, momento: Momento) -> Momento:
        if self.indisponivel:
            raise Indisponivel("chroma fora do ar (fake)")
        if momento.id in self.momentos:
            return self.momentos[momento.id]
        self.momentos[momento.id] = momento
        self.gravacoes += 1
        if self.incerto_uma_vez:
            self.incerto_uma_vez = False
            raise EscritaIncerta("confirmação perdida (fake)")
        return momento

    def obter(self, diario_id: str, momento_id: str) -> Momento:
        m = self.momentos.get(momento_id)
        if m is None or m.diario_id != diario_id:
            raise NaoEncontrado(momento_id)
        return m

    def existe(self, diario_id: str, momento_id: str) -> bool:
        if self.indisponivel:
            raise Indisponivel("chroma fora do ar (fake)")
        m = self.momentos.get(momento_id)
        return m is not None and m.diario_id == diario_id

    def buscar(self, diario_id, consulta, *, inicio=None, fim=None, categoria=None, limite=5) -> list[MomentoResumo]:
        if self.indisponivel:
            raise Indisponivel("chroma fora do ar (fake)")
        alvo = _palavras(consulta)
        candidatos = [
            m for m in self.momentos.values()
            if m.diario_id == diario_id
            and (categoria is None or m.categoria == categoria)
            and (inicio is None or (m.data_do_acontecimento and m.data_do_acontecimento >= inicio))
            and (fim is None or (m.data_do_acontecimento and m.data_do_acontecimento <= fim))
        ]
        candidatos.sort(key=lambda m: len(alvo & _palavras(m.resumo)), reverse=True)
        return [
            MomentoResumo(m.id, m.resumo, m.data_do_acontecimento, m.categoria,
                          tuple(e.rotulo for e in m.classificacao.emocoes))
            for m in candidatos[:limite]
        ]

    def listar_periodo(self, diario_id, inicio, fim, *, cursor=None, limite=200):
        itens = sorted(
            (m for m in self.momentos.values() if m.diario_id == diario_id and m.data_do_acontecimento
             and inicio <= m.data_do_acontecimento <= fim),
            key=lambda m: (m.data_do_acontecimento, m.id),
        )
        inicio_idx = int(cursor or 0)
        pagina = itens[inicio_idx:inicio_idx + limite]
        proximo = str(inicio_idx + limite) if inicio_idx + limite < len(itens) else None
        return pagina, proximo


# --------------------------------------------------------------------------- PerfilRepo
@dataclass
class PerfilRepoFake:
    memorias: dict[str, MemoriaPerfil] = field(default_factory=dict)
    hoje: date = date(2026, 12, 10)
    indisponivel: bool = False

    def adicionar(self, usuario_id: str, texto: str, *, tipo: str = "contexto", prioritario=False,
                  estado=EstadoMemoria.ATIVO) -> MemoriaPerfil:
        m = MemoriaPerfil(f"mem_{uuid.uuid4().hex[:8]}", usuario_id, tipo, texto, OrigemMemoria.CHAT,
                          estado, prioritario, None, self.hoje, 1)
        self.memorias[m.id] = m
        return m

    def listar_ativas(self, usuario_id: str) -> list[MemoriaPerfil]:
        return [m for m in self.memorias.values() if m.usuario_id == usuario_id and m.estado is EstadoMemoria.ATIVO]

    def obter(self, usuario_id: str, memoria_id: str) -> MemoriaPerfil:
        m = self.memorias.get(memoria_id)
        if m is None or m.usuario_id != usuario_id:
            raise NaoEncontrado(memoria_id)
        return m

    def aplicar(self, usuario_id: str, proposta: PropostaMemoria) -> tuple[StatusProposta, MemoriaPerfil | None]:
        if self.indisponivel:
            raise Indisponivel("postgres fora do ar (fake)")
        # Repetição: mesmo assunto já guardado -> sem alteração, preserva o ID.
        for m in self.listar_ativas(usuario_id):
            if m.texto.strip().lower() == proposta.texto.strip().lower():
                return StatusProposta.SEM_ALTERACAO, m
        if proposta.memoria_id is None:
            nova = MemoriaPerfil(proposta.acao_id.replace("act_", "mem_"), usuario_id, "contexto", proposta.texto,
                                 OrigemMemoria.CHAT, EstadoMemoria.ATIVO, False, proposta.declarado_em, self.hoje, 1)
            self.memorias[nova.id] = nova
            return StatusProposta.PROPOSTA_PENDENTE, nova
        atual = self.obter(usuario_id, proposta.memoria_id)
        if proposta.revisao_esperada is not None and proposta.revisao_esperada != atual.revisao:
            return StatusProposta.REQUER_ESCLARECIMENTO, atual
        nova = replace(atual, texto=proposta.texto, revisao=atual.revisao + 1, atualizado_em=self.hoje,
                       declarado_em=proposta.declarado_em or atual.declarado_em)
        self.memorias[nova.id] = nova
        return StatusProposta.PROPOSTA_PENDENTE, nova


# --------------------------------------------------------------------------- JobRepo
@dataclass
class JobRepoFake:
    jobs: dict[str, JobRelatorio] = field(default_factory=dict)
    tokens: dict[str, str] = field(default_factory=dict)
    relatorios: dict[str, Relatorio] = field(default_factory=dict)

    def criar(self, diario_id, inicio, fim, com_sintese, chave) -> JobRelatorio:
        job_id = "job_" + hashlib.sha256(f"{diario_id}:{chave}".encode()).hexdigest()[:10]
        if job_id not in self.jobs:
            self.jobs[job_id] = JobRelatorio(job_id, job_id.replace("job_", "rel_"), diario_id, inicio, fim,
                                             com_sintese, EstadoJob.PENDENTE)
        return self.jobs[job_id]

    def reivindicar(self, job_id):
        job = self.jobs[job_id]
        if job_id in self.tokens or job.estado in (EstadoJob.CONCLUIDO, EstadoJob.FALHOU):
            return None
        token = uuid.uuid4().hex
        self.tokens[job_id] = token
        self.jobs[job_id] = replace(job, estado=EstadoJob.PROCESSANDO, tentativas=job.tentativas + 1)
        return self.jobs[job_id], token

    def concluir(self, job_id, token, relatorio) -> bool:
        if self.tokens.get(job_id) != token:
            return False
        self.relatorios[job_id] = relatorio
        self.jobs[job_id] = replace(self.jobs[job_id], estado=EstadoJob.CONCLUIDO)
        del self.tokens[job_id]
        return True

    def falhar(self, job_id, token, codigo) -> None:
        if self.tokens.get(job_id) == token:
            self.jobs[job_id] = replace(self.jobs[job_id], estado=EstadoJob.FALHOU)
            del self.tokens[job_id]


# --------------------------------------------------------------------------- provedores
@dataclass
class TriagemFake:
    """Por padrão libera tudo. `respostas` mapeia trecho da mensagem -> decisão."""

    padrao: DecisaoTriagem = DecisaoTriagem.LIBERA
    respostas: dict[str, DecisaoTriagem] = field(default_factory=dict)
    contexto: DecisaoTriagem = DecisaoTriagem.ALERTA  # usado para confirmar escaladas tardias
    chamadas: int = 0
    chamadas_contexto: int = 0

    def avaliar(self, texto: str) -> DecisaoTriagem:
        self.chamadas += 1
        for trecho, decisao in self.respostas.items():
            if trecho in texto:
                return decisao
        return self.padrao

    def avaliar_contexto(self, historico: list[Mensagem], texto: str) -> DecisaoTriagem:
        self.chamadas_contexto += 1
        return self.contexto


@dataclass
class ClassificacaoFake:
    resultado: ResultadoClassificacao = field(
        default_factory=lambda: ResultadoClassificacao(EstadoClassificacao.SEM_ROTULO))
    chamadas: list[str] = field(default_factory=list)

    def classificar(self, trecho: str) -> ResultadoClassificacao:
        self.chamadas.append(trecho)
        return self.resultado


@dataclass
class ModeloFake:
    """Embrulha um BaseChatModel falso construído pelo teste."""

    modelo: object

    def chat_model(self):
        return self.modelo


@dataclass
class ReferenciasFake:
    trechos: list[TrechoReferencia] = field(default_factory=list)
    indisponivel: bool = False

    def buscar(self, pergunta: str, limite: int = 4) -> tuple[StatusLeitura, list[TrechoReferencia]]:
        if self.indisponivel:
            return StatusLeitura.INDISPONIVEL, []
        alvo = _palavras(pergunta)
        achados = [t for t in self.trechos if alvo & _palavras(t.texto + " " + t.secao)]
        return (StatusLeitura.OK if achados else StatusLeitura.SEM_RESULTADOS), achados[:limite]


@dataclass
class PlacesFake:
    resultado: ResultadoApoioProximo = field(
        default_factory=lambda: ResultadoApoioProximo(EstadoApoioProximo.SEM_RESULTADOS))
    chamadas: int = 0

    def buscar(self, latitude: float, longitude: float) -> ResultadoApoioProximo:
        self.chamadas += 1
        return self.resultado


@dataclass
class BrokerFake:
    publicadas: list[dict] = field(default_factory=list)

    def publicar(self, tipo: str, versao: int, job_id: str) -> None:
        self.publicadas.append({"versao": versao, "tipo": tipo, "job_id": job_id})


@dataclass
class RelogioFake:
    data: date | None = date(2026, 12, 10)

    def hoje(self, fuso_iana: str | None) -> date | None:
        return self.data
from dataclasses import replace
from datetime import date

from equilibrium.dominio import tipos as t


class FakeTriagem:
    def __init__(self, decisao: t.DecisaoTriagem = "liberado"):
        self.decisao = decisao
        self.mensagens: list[str] = []

    def avaliar(self, mensagem: str) -> t.DecisaoTriagem:
        self.mensagens.append(mensagem)
        return self.decisao


class FakeClassificacao:
    def __init__(self, estado: t.EstadoClassificacao = "classificada", emocoes=None):
        self.estado = estado
        self.emocoes = list(emocoes or [])
        self.trechos: list[str] = []

    def classificar(self, trecho: str) -> tuple[t.EstadoClassificacao, list]:
        self.trechos.append(trecho)
        return self.estado, self.emocoes


class FakeChatRepo:
    def __init__(self):
        self.conversas: dict[str, t.Conversa] = {}
        self.mensagens: list[t.Mensagem] = []
        self.turnos: dict[str, t.Turno] = {}

    def obter_ativa(self, usuario_id):
        for c in self.conversas.values():
            if c.usuario_id == usuario_id and c.estado == "ativa":
                return c
        return None

    def substituir(self, usuario_id, conversa_esperada, confirmar_exclusao):
        nova = t.Conversa(id=f"conv_{len(self.conversas) + 1}", usuario_id=usuario_id, estado="ativa")
        self.conversas[nova.id] = nova
        return nova

    def listar_mensagens(self, conversa_id, cursor=None):
        itens = [m for m in self.mensagens if m.conversa_id == conversa_id]
        return t.Pagina(itens=sorted(itens, key=lambda m: m.ordem))

    def reservar_turno(self, conversa_id, chave_idempotencia, hash_requisicao):
        turno = t.Turno(
            id=f"trn_{len(self.turnos) + 1}",
            conversa_id=conversa_id,
            chave_idempotencia=chave_idempotencia,
            hash_requisicao=hash_requisicao,
            data_local=date.today(),
        )
        self.turnos[turno.id] = turno
        return turno

    def concluir_turno(self, turno_id, estado, resposta, efeitos):
        atual = self.turnos[turno_id]
        self.turnos[turno_id] = replace(
            atual, estado=estado, recibo={"resposta": resposta, "efeitos": list(efeitos)}
        )

    def turno_por_chave(self, conversa_id, chave_idempotencia):
        for turno in self.turnos.values():
            if turno.conversa_id == conversa_id and turno.chave_idempotencia == chave_idempotencia:
                return turno
        return None


class FakeMomentoRepo:
    def __init__(self):
        self.momentos: dict[tuple[str, str], t.Momento] = {}

    def criar(self, momento):
        self.momentos[(momento.diario_id, momento.id)] = momento
        return t.Efeito(
            acao_id=momento.id, tipo="momento_criado", recurso_id=momento.id,
            resumo=momento.resumo, data_do_acontecimento=momento.data_do_acontecimento,
            data_do_registro=momento.data_do_registro,
            classificacao=momento.estado_classificacao, desfazivel=True,
        )

    def obter(self, diario_id, momento_id):
        return self.momentos.get((diario_id, momento_id))

    def listar(self, diario_id, inicio=None, fim=None, categoria=None, cursor=None):
        itens = [m for (d, _), m in self.momentos.items() if d == diario_id]
        return t.Pagina(itens=itens)

    def editar(self, diario_id, momento_id, revisao, campos):
        atual = self.momentos[(diario_id, momento_id)]
        novo = replace(atual, **campos, revisao=revisao)
        self.momentos[(diario_id, momento_id)] = novo
        return novo

    def excluir(self, diario_id, momento_id, revisao):
        self.momentos.pop((diario_id, momento_id), None)

    def buscar_semantico(self, diario_id, consulta, inicio=None, fim=None, categoria=None):
        return [m for (d, _), m in self.momentos.items() if d == diario_id]

    def projecao_worker(self, diario_id, inicio, fim, cursor=None):
        return t.Pagina(itens=[])


class FakePerfilRepo:
    def __init__(self):
        self.memorias: dict[str, t.MemoriaPerfil] = {}

    def listar(self, usuario_id, estado=None):
        itens = [m for m in self.memorias.values() if m.usuario_id == usuario_id]
        if estado:
            itens = [m for m in itens if m.estado == estado]
        return itens

    def criar(self, memoria):
        self.memorias[memoria.id] = memoria
        return memoria

    def editar(self, usuario_id, memoria_id, revisao, campos):
        atual = self.memorias[memoria_id]
        novo = replace(atual, **campos, revisao=revisao)
        self.memorias[memoria_id] = novo
        return novo

    def arquivar(self, usuario_id, memoria_id, revisao):
        atual = self.memorias[memoria_id]
        self.memorias[memoria_id] = replace(atual, estado="arquivado")

    def excluir(self, usuario_id, memoria_id, revisao):
        self.memorias.pop(memoria_id, None)


class FakeJobRepo:
    def __init__(self):
        self.relatorios: dict[str, t.Relatorio] = {}
        self.publicadas: list[str] = []
        self.enviadas: set[str] = set()
        self.chaves: dict[tuple[str, str], str] = {}
        self.jobs: dict[str, dict] = {}

    def criar(self, diario_id, inicio, fim, sintese, chave_idempotencia=None, hash_pedido=None):
        if chave_idempotencia is not None:
            existente = self.chaves.get((diario_id, chave_idempotencia))
            if existente is not None:
                return self.relatorios[existente]
        relatorio = t.Relatorio(
            id=f"rel_{len(self.relatorios) + 1}",
            job_id=f"job_{len(self.relatorios) + 1}",
            diario_id=diario_id, periodo_inicio=inicio, periodo_fim=fim,
            estado="pendente",
        )
        self.relatorios[relatorio.id] = relatorio
        self.jobs[relatorio.job_id] = {
            "diario_id": diario_id, "inicio": inicio, "fim": fim,
            "sintese": sintese, "estado": "pendente",
        }
        if chave_idempotencia is not None:
            self.chaves[(diario_id, chave_idempotencia)] = relatorio.id
        return relatorio

    def publicar_pendentes(self):
        for r in self.relatorios.values():
            if r.estado == "pendente":
                self.publicadas.append(r.job_id)

    def obter_job(self, job_id):
        return dict(self.jobs[job_id]) if job_id in self.jobs else None

    def obter_outbox_pendente(self):
        return [job_id for job_id in self.jobs if job_id not in self.enviadas]

    def marcar_enviada(self, job_id):
        self.enviadas.add(job_id)

    def obter_reentregar(self):
        return [
            job_id
            for job_id, job in self.jobs.items()
            if job.get("estado") == "processando" and job.get("token_expirado")
        ]

    def reivindicar(self, job_id):
        return "token-teste"

    def concluir(self, job_id, token, relatorio):
        self.relatorios[relatorio.id] = replace(relatorio, estado="concluido")
        if job_id in self.jobs:
            self.jobs[job_id]["estado"] = "concluido"

    def falhar(self, job_id, token, codigo_erro):
        if job_id in self.jobs:
            self.jobs[job_id]["estado"] = "falhou"

    def consultar(self, diario_id, relatorio_id):
        relatorio = self.relatorios.get(relatorio_id)
        return relatorio if relatorio and relatorio.diario_id == diario_id else None

    def listar(self, diario_id):
        return [r for r in self.relatorios.values() if r.diario_id == diario_id]


class FakePlaces:
    def __init__(self, resultado=None):
        self.resultado = resultado or t.ResultadoApoioProximo(estado="indisponivel")
        self.buscas: list[tuple[float, float]] = []

    def buscar(self, latitude, longitude):
        self.buscas.append((latitude, longitude))
        return self.resultado


class FakeBroker:
    def __init__(self):
        self.publicados: list[str] = []

    def publicar(self, job_id):
        self.publicados.append(job_id)
