"""Implementações fake dos ports, para testes de domínio (§2).

Injetadas pelos mesmos contratos; nenhuma toca banco, rede ou arquivo.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

from equilibrium.dominio import tipos as t


class FakeTriagem:
    def __init__(self, decisao: t.DecisaoTriagem = "liberado",
                 decisao_contexto: t.DecisaoTriagem = "alerta"):
        self.decisao = decisao
        self.decisao_contexto = decisao_contexto
        self.mensagens: list[str] = []
        self.contextos: list[tuple[list[str], str]] = []

    def avaliar(self, mensagem: str) -> t.DecisaoTriagem:
        self.mensagens.append(mensagem)
        return self.decisao

    def avaliar_contexto(self, historico: list[str], mensagem: str) -> t.DecisaoTriagem:
        self.contextos.append((list(historico), mensagem))
        return self.decisao_contexto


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
        self.data_local: date | None = None  # testes fixam a data local do aceite

    def obter_ativa(self, usuario_id):
        for c in self.conversas.values():
            if c.usuario_id == usuario_id and c.estado == "ativa":
                return c
        return None

    def substituir(self, usuario_id, conversa_esperada, confirmar_exclusao, saudacao_inicial=None):
        ativa = self.obter_ativa(usuario_id)
        if ativa is not None:
            self.conversas[ativa.id] = replace(ativa, estado="encerrada")
        nova = t.Conversa(id=f"conv_{len(self.conversas) + 1}", usuario_id=usuario_id, estado="ativa")
        self.conversas[nova.id] = nova
        if saudacao_inicial and saudacao_inicial.strip():
            self.mensagens.append(
                t.Mensagem(
                    id=f"msg_{len(self.mensagens) + 1}",
                    conversa_id=nova.id,
                    ordem=1,
                    papel="assistente",
                    texto=saudacao_inicial.strip(),
                    turno_id=None,
                )
            )
        return nova

    def listar_mensagens(self, conversa_id, cursor=None):
        itens = [m for m in self.mensagens if m.conversa_id == conversa_id]
        return t.Pagina(itens=sorted(itens, key=lambda m: m.ordem))

    def ultimas_mensagens(self, conversa_id, limite):
        itens = sorted((m for m in self.mensagens if m.conversa_id == conversa_id), key=lambda m: m.ordem)
        return itens[-limite:] if limite > 0 else []

    def reservar_turno(self, conversa_id, chave_idempotencia, hash_requisicao):
        existente = self.turno_por_chave(conversa_id, chave_idempotencia)
        if existente is not None:
            if existente.hash_requisicao != hash_requisicao:
                return "chave_idempotencia_em_conflito"
            return existente if existente.estado is not None else "turno_em_processamento"
        # Turnos da mesma conversa são serializados (§3).
        if any(tr.conversa_id == conversa_id and tr.estado is None and tr.codigo is None
               for tr in self.turnos.values()):
            return "turno_em_processamento"
        turno = t.Turno(
            id=f"trn_{len(self.turnos) + 1}",
            conversa_id=conversa_id,
            chave_idempotencia=chave_idempotencia,
            hash_requisicao=hash_requisicao,
            data_local=self.data_local or date.today(),
            criado_em=datetime.now(timezone.utc).isoformat(),
        )
        self.turnos[turno.id] = turno
        return turno

    def concluir_turno(self, turno_id, estado, resposta, efeitos, codigo=None,
                       mensagem_usuario=None, encerrar_conversa=False):
        atual = self.turnos[turno_id]
        self.turnos[turno_id] = replace(
            atual, estado=estado, codigo=codigo,
            recibo={"resposta": resposta, "efeitos": list(efeitos), "conversa_encerrada": encerrar_conversa},
        )
        conversa = self.conversas.get(atual.conversa_id)
        if mensagem_usuario is None or estado is None or codigo is not None:
            return True
        if conversa is None or conversa.estado != "ativa":
            return True  # Chat substituído: nada entra no histórico de uma conversa encerrada
        ordem = max((m.ordem for m in self.mensagens if m.conversa_id == atual.conversa_id), default=0)
        for papel, texto in (("usuario", mensagem_usuario), ("assistente", resposta)):
            ordem += 1
            self.mensagens.append(t.Mensagem(
                id=f"msg_{len(self.mensagens) + 1}", conversa_id=atual.conversa_id, ordem=ordem,
                papel=papel, texto=texto, turno_id=turno_id,
            ))
        if encerrar_conversa:
            self.conversas[atual.conversa_id] = replace(
                conversa, estado="encerrada", encerramento=datetime.now(timezone.utc)
            )
        return True

    def obter_turno(self, turno_id):
        return self.turnos.get(turno_id)

    def encerrar_turno_abandonado(self, turno_id):
        return None  # fake: sem turno abandonado

    def turno_por_chave(self, conversa_id, chave_idempotencia):
        for turno in self.turnos.values():
            if turno.conversa_id == conversa_id and turno.chave_idempotencia == chave_idempotencia:
                return turno
        return None


class FakeMomentoRepo:
    def __init__(self):
        self.momentos: dict[tuple[str, str], t.Momento] = {}

    def criar(self, momento):
        momento = self.momentos.setdefault((momento.diario_id, momento.id), momento)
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


class FakeAcaoRepo:
    def __init__(self):
        self.acoes: dict[str, t.Acao] = {}
        self.revisoes: dict[str, int] = {}

    def registrar(self, acao):
        return self.acoes.setdefault(acao.id, acao)

    def marcar(self, acao_id, estado, revisao_efetivada=None, payload=None):
        atual = self.acoes[acao_id]
        if atual.dominio == "momentos" and estado in ("confirmado", "desfeita") and atual.estado != estado:
            self.revisoes[atual.diario_id] = self.revisoes.get(atual.diario_id, 0) + 1
        novo = replace(
            atual, estado=estado,
            revisao_efetivada=revisao_efetivada if revisao_efetivada is not None else atual.revisao_efetivada,
            payload={**atual.payload, **(payload or {})},
            vence_em=(datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
            if estado == "confirmado" else atual.vence_em,
        )
        self.acoes[acao_id] = novo
        return novo

    def obter(self, usuario_id, acao_id):
        acao = self.acoes.get(acao_id)
        return acao if acao and acao.usuario_id == usuario_id else None

    def do_turno(self, turno_id):
        return [a for a in self.acoes.values() if a.turno_id == turno_id]

    def estado_diario(self, diario_id):
        pendentes = frozenset(
            a.alvo_id for a in self.acoes.values()
            if a.diario_id == diario_id and a.dominio == "momentos" and a.estado in ("pendente", "incerto")
        )
        return t.EstadoDiario(revisao=self.revisoes.get(diario_id, 0), pendentes=pendentes)


class FakeOnboardingRepo:
    """Onboarding sobre um `FakePerfilRepo`, com as mesmas regras do repositório real."""

    def __init__(self, perfil: "FakePerfilRepo"):
        self.perfil = perfil
        self.formularios: dict[str, t.FormularioAnamnese] = {}
        self.valores: dict[str, object] = {}

    def publicar(self, formulario):
        self.formularios[formulario.versao] = formulario

    def formulario(self, versao=None):
        if versao is None:
            return list(self.formularios.values())[-1] if self.formularios else None
        return self.formularios.get(versao)

    def _item(self, usuario_id, chave):
        itens = [m for m in self.perfil.memorias.values()
                 if m.usuario_id == usuario_id and m.chave_semantica == chave]
        itens.sort(key=lambda m: m.estado != "ativo")
        return itens[0] if itens else None

    def estado(self, usuario_id, formulario):
        itens = []
        for campo in formulario.campos:
            m = self._item(usuario_id, campo.chave_semantica)
            if m is not None:
                itens.append(t.ItemOnboarding(campo.campo_id, m.id, self.valores.get(m.id), m.texto,
                                              m.revisao, m.estado))
        return itens

    def aplicar(self, usuario_id, formulario, respostas, data):
        from equilibrium.bordas.erros import Conflito
        from equilibrium.dominio.onboarding import texto_da_memoria

        copia, valores = dict(self.perfil.memorias), dict(self.valores)  # tudo ou nada
        campos = {c.campo_id: c for c in formulario.campos}
        gravados = []
        try:
            for r in respostas:
                campo = campos[r.campo_id]
                texto = texto_da_memoria(campo, r.valor)
                atual = self._item(usuario_id, campo.chave_semantica)
                if atual is not None and atual.estado != "ativo":
                    raise Conflito("memória arquivada")
                if atual is None:
                    if r.revisao_esperada is not None:
                        raise Conflito("memória não existe mais")
                    atual = t.MemoriaPerfil(id=f"mem_{len(self.perfil.memorias) + 1}", usuario_id=usuario_id,
                                            tipo=campo.tipo_memoria, texto=texto, origem="onboarding",
                                            prioritario=True, declarado_em=data, atualizado_em=data,
                                            chave_semantica=campo.chave_semantica, versao_formulario=formulario.versao)
                elif self.valores.get(atual.id) == r.valor and atual.texto == texto:
                    pass
                elif r.revisao_esperada != atual.revisao:
                    raise Conflito("revisão divergente")
                else:
                    atual = replace(atual, texto=texto, revisao=atual.revisao + 1, declarado_em=data,
                                    atualizado_em=data, versao_formulario=formulario.versao)
                self.perfil.memorias[atual.id] = atual
                self.valores[atual.id] = r.valor
                gravados.append(t.ItemOnboarding(campo.campo_id, atual.id, r.valor, texto, atual.revisao, "ativo"))
        except Conflito:
            self.perfil.memorias, self.valores = copia, valores
            raise
        return gravados


class FakeReferencias:
    def __init__(self, trechos=None, status: t.StatusLeitura | None = None):
        self.trechos = list(trechos or [])
        self.status = status
        self.perguntas: list[str] = []

    def buscar(self, pergunta, limite=4):
        self.perguntas.append(pergunta)
        if self.status is not None:
            return self.status, []
        palavras = {p for p in pergunta.lower().split() if len(p) > 3}
        achados = [tr for tr in self.trechos if palavras & set(tr.texto.lower().split())][:limite]
        return ("ok" if achados else "sem_resultados"), achados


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
