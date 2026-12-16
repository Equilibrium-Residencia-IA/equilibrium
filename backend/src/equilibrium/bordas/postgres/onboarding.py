"""Implementação PostgreSQL do port `OnboardingRepo` (§1 "Contrato proposto do onboarding").

Formulários e campos ficam em `formularios_anamnese`/`campos_anamnese` (migração 0005).
As respostas viram itens de `memorias_perfil` com `origem = 'onboarding'`, chave semântica
estável e o valor bruto em `valor_onboarding`. O lote inteiro roda numa transação: um
conflito em qualquer campo desfaz tudo.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import date
from typing import Iterator
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito
from equilibrium.dominio import tipos as t
from equilibrium.dominio.onboarding import texto_da_memoria


def _campo(linha: dict) -> t.CampoAnamnese:
    return t.CampoAnamnese(
        campo_id=linha["campo_id"], chave_semantica=linha["chave_semantica"], tipo=linha["tipo"],
        tipo_memoria=linha["tipo_memoria"], modelo_texto=linha["modelo_texto"],
        regras=linha["regras"] or {}, ordem=linha["ordem"],
    )


def _conflito(mensagem: str, codigo: str = "conflito") -> Conflito:
    erro = Conflito(mensagem)
    erro.codigo = codigo  # type: ignore[attr-defined]
    return erro


class OnboardingRepoPostgres:
    def __init__(self, conexao: psycopg.Connection | None = None) -> None:
        self._conexao = conexao

    @contextmanager
    def _conexao_aberta(self) -> Iterator[psycopg.Connection]:
        if self._conexao is not None:
            yield self._conexao
        else:
            with conectar() as conexao:
                yield conexao

    # ------------------------------------------------------------------ formulários
    def publicar(self, formulario: t.FormularioAnamnese) -> None:
        """Grava e publica uma versão nova. Versão existente é imutável: `Conflito`."""
        with self._conexao_aberta() as conexao, conexao.cursor() as cur:
            try:
                cur.execute("INSERT INTO formularios_anamnese (versao, estado) VALUES (%s, 'rascunho')",
                            (formulario.versao,))
            except psycopg.errors.UniqueViolation:
                raise _conflito("versão de formulário já existe") from None
            cur.executemany(
                "INSERT INTO campos_anamnese (versao, campo_id, chave_semantica, tipo, tipo_memoria,"
                " modelo_texto, regras, ordem) VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s)",
                [(formulario.versao, c.campo_id, c.chave_semantica, c.tipo, c.tipo_memoria, c.modelo_texto,
                  json.dumps(c.regras), c.ordem) for c in formulario.campos],
            )
            cur.execute("UPDATE formularios_anamnese SET estado = 'publicado', publicado_em = now()"
                        " WHERE versao = %s", (formulario.versao,))

    def formulario(self, versao: str | None = None) -> t.FormularioAnamnese | None:
        with self._conexao_aberta() as conexao, conexao.cursor(row_factory=dict_row) as cur:
            if versao is None:
                linha = cur.execute("SELECT versao FROM formularios_anamnese WHERE estado = 'publicado'"
                                    " ORDER BY publicado_em DESC LIMIT 1").fetchone()
            else:
                linha = cur.execute("SELECT versao FROM formularios_anamnese WHERE versao = %s"
                                    " AND estado = 'publicado'", (versao,)).fetchone()
            if linha is None:
                return None
            campos = cur.execute("SELECT * FROM campos_anamnese WHERE versao = %s ORDER BY ordem, campo_id",
                                 (linha["versao"],)).fetchall()
        return t.FormularioAnamnese(versao=linha["versao"], campos=tuple(_campo(c) for c in campos))

    # ------------------------------------------------------------------ respostas
    def estado(self, usuario_id: str, formulario: t.FormularioAnamnese) -> list[t.ItemOnboarding]:
        por_chave = {c.chave_semantica: c for c in formulario.campos}
        with self._conexao_aberta() as conexao, conexao.cursor(row_factory=dict_row) as cur:
            linhas = cur.execute(
                "SELECT id, chave_semantica, texto, revisao, estado, valor_onboarding FROM memorias_perfil"
                " WHERE usuario_id = %s AND chave_semantica = ANY(%s)"
                " ORDER BY (estado = 'ativo') DESC, atualizado_em DESC NULLS LAST",
                (usuario_id, list(por_chave)),
            ).fetchall()
        itens: dict[str, t.ItemOnboarding] = {}
        for linha in linhas:
            campo = por_chave[linha["chave_semantica"]]
            itens.setdefault(campo.campo_id, t.ItemOnboarding(
                campo_id=campo.campo_id, memoria_id=str(linha["id"]), valor=linha["valor_onboarding"],
                texto=linha["texto"], revisao=linha["revisao"], estado=linha["estado"],
            ))
        return list(itens.values())

    def aplicar(self, usuario_id: str, formulario: t.FormularioAnamnese,
                respostas: list[t.RespostaOnboarding], data: date) -> list[t.ItemOnboarding]:
        campos = {c.campo_id: c for c in formulario.campos}
        gravados: list[t.ItemOnboarding] = []
        with self._conexao_aberta() as conexao, conexao.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"perfil:{usuario_id}",))
            for resposta in respostas:
                campo = campos[resposta.campo_id]
                texto = texto_da_memoria(campo, resposta.valor)
                atual = cur.execute(
                    "SELECT id, texto, revisao, estado, valor_onboarding FROM memorias_perfil"
                    " WHERE usuario_id = %s AND chave_semantica = %s"
                    " ORDER BY (estado = 'ativo') DESC, atualizado_em DESC NULLS LAST LIMIT 1 FOR UPDATE",
                    (usuario_id, campo.chave_semantica),
                ).fetchone()
                if atual is not None and atual["estado"] != "ativo":
                    # Arquivamento prevalece sobre formulário; restaurar é ação explícita.
                    raise _conflito(f"{campo.campo_id}: memória arquivada", "memoria_arquivada")
                if atual is None:
                    if resposta.revisao_esperada is not None:
                        # Havia revisão: o item foi excluído. Recadastrar exige ação explícita.
                        raise _conflito(f"{campo.campo_id}: memória não existe mais", "memoria_excluida")
                    linha = cur.execute(
                        "INSERT INTO memorias_perfil (id, usuario_id, tipo, texto, origem, estado, prioritario,"
                        " declarado_em, atualizado_em, revisao, chave_semantica, versao_formulario,"
                        " valor_onboarding, revisao_sincronizacao)"
                        " VALUES (%s, %s, %s, %s, 'onboarding', 'ativo', TRUE, %s, %s, 1, %s, %s, %s::jsonb, 1)"
                        " RETURNING id, revisao",
                        (uuid4(), usuario_id, campo.tipo_memoria, texto, data, data, campo.chave_semantica,
                         formulario.versao, json.dumps(resposta.valor)),
                    ).fetchone()
                elif atual["valor_onboarding"] == resposta.valor and atual["texto"] == texto:
                    linha = atual  # valor idêntico: inofensivo, sem nova revisão
                elif resposta.revisao_esperada != atual["revisao"]:
                    raise _conflito(f"{campo.campo_id}: revisão divergente", "revisao_divergente")
                else:
                    linha = cur.execute(
                        "UPDATE memorias_perfil SET texto = %s, valor_onboarding = %s::jsonb,"
                        " versao_formulario = %s, declarado_em = %s, atualizado_em = %s,"
                        " revisao = revisao + 1, revisao_sincronizacao = revisao + 1"
                        " WHERE id = %s RETURNING id, revisao",
                        (texto, json.dumps(resposta.valor), formulario.versao, data, data, atual["id"]),
                    ).fetchone()
                assert linha is not None
                gravados.append(t.ItemOnboarding(campo_id=campo.campo_id, memoria_id=str(linha["id"]),
                                                 valor=resposta.valor, texto=texto, revisao=linha["revisao"],
                                                 estado="ativo"))
        return gravados
