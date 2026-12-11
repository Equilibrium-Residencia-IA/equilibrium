"""Implementações fake dos ports, para testes de domínio (§2).

Injetadas pelos mesmos contratos; nenhuma toca banco, rede ou arquivo.
"""

from __future__ import annotations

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
