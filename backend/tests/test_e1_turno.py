"""E1: curadoria por assunto, status de escrita das ferramentas, contexto do Perfil e histórico limitado."""

import unittest
from dataclasses import replace
from datetime import date
from uuid import uuid4

from equilibrium.agentes.anamnese_checkin import curadoria
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t

from test_turno_assistente import FALA_CLARA, HOJE, Base, memoria, momento


def mem(id_, texto, tipo="contexto", prioritario=False, dia=1, revisao=1):
    return t.MemoriaPerfil(id=id_, usuario_id="usr_1", tipo=tipo, texto=texto, origem="chat",
                           prioritario=prioritario, atualizado_em=date(2026, 12, dia), revisao=revisao)


class TestCuradoria(unittest.TestCase):
    def test_mesma_informacao_com_outras_palavras_e_equivalente(self):
        ativos = [mem("m1", "Minha irmã Clara me apoia.")]
        veredito, item = curadoria.comparar("Clara, minha irmã, é quem me apoia", ativos)
        self.assertEqual((veredito, item.id), ("equivalente", "m1"))

    def test_mesmo_assunto_com_valor_diferente_e_ambiguo(self):
        veredito, item = curadoria.comparar("Tem 29 anos.", [mem("m1", "Tem 28 anos.")])
        self.assertEqual((veredito, item.id), ("ambigua", "m1"))

    def test_assunto_diferente_e_nova(self):
        veredito, item = curadoria.comparar("Gosta de caminhar de manhã.", [mem("m1", "Tem 28 anos.")])
        self.assertEqual((veredito, item), ("nova", None))

    def test_sem_memorias_e_nova(self):
        self.assertEqual(curadoria.comparar("Qualquer coisa.", []), ("nova", None))


class TestStatusDeEscrita(Base):
    def _resultado_da_ferramenta(self):
        return self.modelo.chamadas[1][-1].content

    def test_proposta_equivalente_nao_duplica_e_o_modelo_recebe_sem_alteracao(self):
        self.montar([[memoria("Clara, minha irmã, é quem me apoia.", "Ela é quem mais me apoia")], "Entendi."])
        self.perfil.criar(mem("m1", "Minha irmã Clara me apoia."))
        r = self.turno(FALA_CLARA)
        self.assertEqual(r.efeitos, ())
        self.assertEqual(list(self.perfil.memorias), ["m1"])
        self.assertIn("sem_alteracao", self._resultado_da_ferramenta())

    def test_ambiguidade_sem_memoria_id_pede_esclarecimento_e_preserva_o_perfil(self):
        self.montar([[memoria("Tem 29 anos.", "Tenho 29 anos agora")], "Qual valor vale?"])
        self.perfil.criar(mem("m1", "Tem 28 anos."))
        r = self.turno("Tenho 29 anos agora, né.")
        self.assertEqual(r.efeitos, ())
        self.assertIn("requer_esclarecimento", self._resultado_da_ferramenta())
        self.assertEqual(self.perfil.memorias["m1"].texto, "Tem 28 anos.")

    def test_ambiguidade_com_memoria_id_corrige_o_mesmo_item(self):
        self.montar([[memoria("Tem 29 anos.", "Tenho 29 anos agora", "m1")], "Anotado."])
        self.perfil.criar(mem("m1", "Tem 28 anos."))
        r = self.turno("Tenho 29 anos agora, né.")
        self.assertEqual([e.tipo for e in r.efeitos], ["memoria_perfil_atualizada"])
        self.assertEqual(self.perfil.memorias["m1"].texto, "Tem 29 anos.")

    def test_perfil_indisponivel_nao_derruba_o_turno_e_a_escrita_devolve_indisponivel(self):
        self.montar([[memoria("Prefere ser chamada de Lu.", "pode me chamar de Lu")], "Certo."])
        self.perfil.listar = lambda *a, **k: (_ for _ in ()).throw(ConnectionError("fora do ar"))
        r = self.turno("Pode me chamar de Lu.")
        self.assertEqual((r.estado, r.efeitos), ("respondido", ()))
        self.assertIn("indisponivel", self._resultado_da_ferramenta())


class TestContextoDoPerfil(Base):
    def test_preferencia_geral_e_assunto_relacionado_entram_antes_do_recente(self):
        self.montar(["ok"])
        for i in range(10):
            self.perfil.criar(mem(f"r{i}", f"Item recente sem relação número {i}.", dia=20 + i))
        self.perfil.criar(mem("trabalho", "Tem uma reunião difícil com a chefe no trabalho.", dia=1))
        self.perfil.criar(mem("pref", "Prefere ser chamada de Bia.", tipo="preferencia_conversa", dia=2))
        escolhidas = [m.id for m in self.servico._memorias(
            t.Contexto("usr_1", "dia_1", "req", None, "trn_1", HOJE), "Hoje no trabalho a chefe me chamou")]
        self.assertEqual(len(escolhidas), 8)
        self.assertEqual(escolhidas[0], "pref")
        self.assertEqual(escolhidas[1], "trabalho")

    def test_empate_de_relevancia_usa_prioridade_e_depois_data(self):
        self.montar(["ok"])
        self.perfil.criar(mem("a", "Algo antigo.", dia=1))
        self.perfil.criar(mem("b", "Algo recente.", dia=9))
        self.perfil.criar(mem("c", "Algo prioritário.", prioritario=True, dia=2))
        ordem = [m.id for m in self.servico._memorias(t.Contexto("usr_1", "dia_1", "req", None, "trn_1", HOJE), "Olá")]
        self.assertEqual(ordem, ["c", "b", "a"])


class ChatContador(fakes.FakeChatRepo):
    def __init__(self):
        super().__init__()
        self.listagens = 0

    def listar_mensagens(self, conversa_id, cursor=None):
        self.listagens += 1
        return super().listar_mensagens(conversa_id, cursor)


class TestHistoricoLimitado(Base):
    def test_le_so_as_ultimas_mensagens_sem_varrer_a_conversa(self):
        chat = ChatContador()
        self.montar(["Certo."], chat=chat)
        chat.data_local = HOJE
        conversa = chat.substituir("usr_1", None, False)
        for i in range(1, 201):
            chat.mensagens.append(t.Mensagem(id=f"m{i}", conversa_id=conversa.id, ordem=i,
                                             papel="usuario" if i % 2 else "assistente", texto=f"fala {i}"))
        self.turno("Oi.", conversa_id=conversa.id)
        enviadas = [m.content for m in self.modelo.chamadas[0] if m.type in ("human", "ai")]
        self.assertEqual(len(enviadas), 13)  # 12 do histórico + a mensagem atual
        self.assertEqual(enviadas[0], "fala 189")
        self.assertEqual(chat.listagens, 0)


try:
    from equilibrium.bordas.db import conectar
    from equilibrium.bordas.postgres.chat import ChatRepoPostgres
except Exception:  # pragma: no cover
    conectar = None


class TestUltimasMensagensPostgres(unittest.TestCase):
    def setUp(self):
        self.id_externo = f"teste-{uuid4().hex}"
        with conectar() as c:
            self.usuario = str(c.execute(
                "INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s) RETURNING id",
                (self.id_externo,)).fetchone()[0])
        self.repo = ChatRepoPostgres()
        self.conversa = self.repo.substituir(self.usuario, None, False)
        with conectar() as c, c.cursor() as cur:
            cur.executemany(
                "INSERT INTO mensagens (conversa_id, ordem, papel, texto) VALUES (%s, %s, %s, %s)",
                [(self.conversa.id, i, "usuario" if i % 2 else "assistente", f"fala {i}") for i in range(1, 501)])

    def tearDown(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.id_externo,))

    def test_devolve_as_ultimas_n_em_ordem_crescente(self):
        itens = self.repo.ultimas_mensagens(self.conversa.id, 12)
        self.assertEqual([m.ordem for m in itens], list(range(489, 501)))
        self.assertEqual(itens[-1].texto, "fala 500")

    def test_n_maior_que_a_conversa_devolve_tudo(self):
        self.assertEqual(len(self.repo.ultimas_mensagens(self.conversa.id, 1000)), 500)


if __name__ == "__main__":
    unittest.main()


class TestClassificacaoTardia(unittest.TestCase):
    """B1.5 (§4): resposta lenta do JEV nunca sobrescreve o texto ou os rótulos de uma revisão mais nova."""

    def setUp(self):
        import tempfile
        import chromadb
        from fastapi.testclient import TestClient
        from equilibrium.api.app import criar_app
        from equilibrium.bordas.chroma.momentos import MomentoRepoChroma
        from test_momento_repo import _embed

        self._pasta = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        colecao = chromadb.PersistentClient(path=self._pasta.name).get_or_create_collection(
            "momentos", metadata={"hnsw:space": "cosine"})
        self.repo = MomentoRepoChroma(colecao=colecao, embed=_embed)
        self.repo.criar(t.Momento("mom-1", "d1", 1, "Resumo", "texto original", "outro", False, None,
                                  date(2026, 12, 10), 0, "sem_rotulo"))

        class JevLento:
            """No meio da classificação do PATCH A, outra edição (B) já gravou a revisão seguinte."""
            def __init__(self, repo):
                self.repo, self.disparar = repo, True

            def classificar(self, trecho):
                if self.disparar and trecho == "texto A":
                    self.disparar = False
                    self.repo.editar("d1", "mom-1", 1, {"trecho_original": "texto B"})
                return "classificada", [{"rotulo": "sadness", "grupo": "sadness", "score": 0.9, "origem": "classificada"}]

        self.jev = JevLento(self.repo)
        app = criar_app(momento_repo=self.repo, classificacao=self.jev,
                        resolver=lambda _tk: t.Contexto(usuario_id="u1", diario_id="d1", request_id="r"))
        self.client = TestClient(app)
        self.auth = {"Authorization": "Bearer x"}

    def tearDown(self):
        self._pasta.cleanup()

    def test_edicao_concorrente_durante_jev_lento_nao_sobrescreve_o_texto_novo(self):
        r = self.client.patch("/v1/momentos/mom-1", headers=self.auth,
                              json={"revisao": 1, "trecho_original": "texto A"})
        self.assertEqual(r.status_code, 409, r.text)
        atual = self.repo.obter("d1", "mom-1")
        self.assertEqual((atual.trecho_original, atual.revisao), ("texto B", 2))
        self.assertEqual(atual.estado_classificacao, "sem_rotulo")  # rótulos de A não vazaram para B
        self.assertEqual(atual.emocoes, [])
