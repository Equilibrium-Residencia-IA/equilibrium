"""B6.7 / REQ-11: backup coordenado, restauração em banco isolado e exclusões que não voltam (§6, §7, §12)."""

import json
import os
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import chromadb
import psycopg

from equilibrium.bordas import identidade
from equilibrium.bordas.chroma.colecao import abrir_colecao_fixada
from equilibrium.bordas.chroma.momentos import DIMENSAO_EMBEDDING, MomentoRepoChroma
from equilibrium.bordas.db import DATABASE_URL, conectar
from equilibrium.bordas.postgres.chat import ChatRepoPostgres
from equilibrium.bordas.postgres.conta import ContaRepoPostgres
from equilibrium.bordas.postgres.perfil import PerfilRepoPostgres
from equilibrium.bordas.postgres.relatorios import JobRepoPostgres
from equilibrium.dominio import tipos as t
from equilibrium.operacao import backup, manutencao, registro_exclusoes, restauracao

MODELO = "paraphrase-multilingual-MiniLM-L12-v2"
RAIZ = Path(__file__).resolve().parents[2]
SENTINELA = "SENTINELA-BACKUP"


def embed(textos):
    return [[(hash(x) % 97) / 97.0] * DIMENSAO_EMBEDDING for x in textos]


def _url_com_banco(nome):
    partes = urlsplit(DATABASE_URL)
    return urlunsplit(partes._replace(path=f"/{nome}"))


class Conta:
    def __init__(self):
        self.externo = f"teste-{uuid4().hex}"
        with conectar() as c:
            self.usuario = str(c.execute("INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s) RETURNING id",
                                         (self.externo,)).fetchone()[0])
            self.diario = str(c.execute("INSERT INTO diarios (usuario_id) VALUES (%s) RETURNING id", (self.usuario,)).fetchone()[0])
        self.h = {"Authorization": f"Bearer {identidade.emitir_token(self.usuario)}"}


def momento(diario, i):
    return t.Momento(id=str(uuid4()), diario_id=diario, revisao=1, resumo=f"resumo {i} {SENTINELA}", trecho_original="x",
                     categoria="outro", envolve_conflito=False, data_do_acontecimento=date(2026, 1, 5),
                     data_do_registro=date(2026, 1, 5), dia_ordinal=date(2026, 1, 5).toordinal(), estado_classificacao="sem_rotulo")


class Ensaio(unittest.TestCase):
    """Origem: o banco de teste (duas contas, Momentos no Chroma). Destino: banco novo, Chroma novo."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.registro = base / "registro" / "exclusoes.jsonl"
        env = patch.dict(os.environ, {"EQ_REGISTRO_EXCLUSOES": str(self.registro), "EXCLUSOES_SEGREDO": "teste"})
        env.start()
        self.addCleanup(env.stop)
        self.cliente = chromadb.PersistentClient(path=str(base / "chroma_origem"))
        self.colecao = abrir_colecao_fixada(self.cliente, "momentos", MODELO, DIMENSAO_EMBEDDING)
        self.momentos = MomentoRepoChroma(self.colecao, embed)
        self.a, self.b = Conta(), Conta()
        self.addCleanup(self._limpar_origem)
        self.perfil, self.chat = PerfilRepoPostgres(), ChatRepoPostgres()
        for c in (self.a, self.b):
            for i in range(3):
                self.momentos.criar(momento(c.diario, i))
            self.perfil.criar(t.MemoriaPerfil(id="", usuario_id=c.usuario, tipo="vinculo", texto=f"Texto {SENTINELA}", origem="chat"))
            conversa = self.chat.substituir(c.usuario, None, False)
            turno = self.chat.reservar_turno(conversa.id, "k", "h")
            self.chat.concluir_turno(turno.id, "respondido", "Resposta", (), mensagem_usuario=f"Fala {SENTINELA}")
            JobRepoPostgres().criar(c.diario, date(2026, 1, 1), date(2026, 1, 31), False, uuid4().hex, "h")
        self.destino_nome = f"eq_teste_rest_{uuid4().hex[:8]}"
        self.destino_url = _url_com_banco(self.destino_nome)
        self.addCleanup(self._apagar_destino)
        self.pasta_backups = base / "backups"

    def _limpar_origem(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = ANY(%s)", ([self.a.externo, self.b.externo],))
            c.execute("DELETE FROM exclusoes_conta WHERE usuario_id = ANY(%s::uuid[])", ([self.a.usuario, self.b.usuario],))
            c.execute("UPDATE controle_operacao SET valor = 'desligada' WHERE chave = 'manutencao'")

    def _apagar_destino(self):
        with psycopg.connect(_url_com_banco("postgres"), autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{self.destino_nome}" WITH (FORCE)')

    def criar_destino(self):
        with psycopg.connect(_url_com_banco("postgres"), autocommit=True) as c:
            c.execute(f'CREATE DATABASE "{self.destino_nome}"')

    def destino_chroma(self):
        cliente = chromadb.PersistentClient(path=str(Path(self.tmp.name) / f"chroma_destino_{uuid4().hex[:6]}"))
        return abrir_colecao_fixada(cliente, "momentos", MODELO, DIMENSAO_EMBEDDING)

    def fazer_backup(self):
        return backup.executar(self.pasta_backups, colecao=self.colecao)

    def restaurar(self, pasta, colecao=None, **kw):
        self.criar_destino() if not getattr(self, "_destino_criado", False) else None
        self._destino_criado = True
        return restauracao.restaurar(pasta, self.destino_url, colecao or self.destino_chroma(), **kw)

    def destino(self, sql, *p):
        with psycopg.connect(self.destino_url) as c:
            return c.execute(sql, p).fetchall()


class TestBackup(Ensaio):
    def test_manifesto_registra_revisoes_hashes_e_so_termina_com_marcador(self):
        pasta = self.fazer_backup()
        manifesto = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
        self.assertTrue((pasta / "COMPLETO").exists())
        ids = {d["diario_id"] for d in manifesto["diarios"]}
        self.assertTrue({self.a.diario, self.b.diario} <= ids)
        self.assertEqual(manifesto["chroma"]["momentos"]["por_diario"][self.a.diario], 3)
        self.assertRegex(manifesto["tabelas"]["usuarios"]["sha256"], r"^[0-9a-f]{64}$")
        self.assertIn("outbox_pendente", manifesto)
        self.assertIn("acoes_incertas", manifesto)
        self.assertEqual(manifesto["migracoes"][-1][:4], sorted(f.name for f in (RAIZ / "backend" / "migrations").glob("????_*.sql") if not f.name.endswith(".down.sql"))[-1][:4])

    def test_pausa_as_mutacoes_durante_o_backup_e_libera_depois(self):
        estados = []
        original = backup._dump_postgres
        def espiao(*a, **k):
            estados.append(manutencao.ativa(ttl=0))
            return original(*a, **k)
        with patch.object(backup, "_dump_postgres", espiao):
            self.fazer_backup()
        self.assertEqual(estados, [True])
        self.assertFalse(manutencao.ativa(ttl=0))

    def test_nao_reabre_se_ja_estava_em_manutencao(self):
        manutencao.definir(True, "manutencao manual")
        self.fazer_backup()
        self.assertTrue(manutencao.ativa(ttl=0))  # quem ligou é quem desliga

    def test_falha_no_meio_nao_deixa_backup_com_cara_de_completo_e_libera_a_pausa(self):
        with patch.object(backup, "_dump_chroma", side_effect=RuntimeError("disco cheio")):
            with self.assertRaises(RuntimeError):
                self.fazer_backup()
        self.assertFalse(manutencao.ativa(ttl=0))
        self.assertEqual([p for p in self.pasta_backups.glob("*") if (p / "COMPLETO").exists()], [])


class TestRestauracao(Ensaio):
    def test_restaura_em_banco_isolado_e_confere_vinculos_e_contagens(self):
        pasta = self.fazer_backup()
        relatorio = self.restaurar(pasta)
        self.assertTrue(relatorio["ok"], relatorio)
        for nome in ("vinculo_conta_diario", "sem_orfaos_chroma", "chroma_por_diario", "contagens_por_conta", "revisoes", "migracoes"):
            self.assertTrue(relatorio["verificacoes"][nome]["ok"], nome)
        self.assertEqual(self.destino("SELECT count(*) FROM memorias_perfil WHERE usuario_id = %s", self.a.usuario)[0][0], 1)

    def test_a_restauracao_deixa_o_trafego_fechado_ate_reabrir_com_verificacao_ok(self):
        relatorio = self.restaurar(self.fazer_backup())
        self.assertTrue(relatorio["ok"])
        self.assertEqual(self.destino("SELECT valor FROM controle_operacao WHERE chave = 'manutencao'")[0][0], "ligada")
        restauracao.reabrir(self.destino_url)
        self.assertEqual(self.destino("SELECT valor FROM controle_operacao WHERE chave = 'manutencao'")[0][0], "desligada")

    def test_conta_excluida_depois_do_backup_continua_excluida_apos_restaurar(self):
        pasta = self.fazer_backup()
        ContaRepoPostgres(self.momentos).excluir(self.a.usuario, self.a.diario)  # exclusão POSTERIOR ao backup
        self.assertEqual(len(registro_exclusoes.ler()), 1)
        destino_colecao = self.destino_chroma()
        relatorio = self.restaurar(pasta, destino_colecao)
        self.assertTrue(relatorio["ok"], relatorio)
        self.assertEqual(self.destino("SELECT count(*) FROM usuarios WHERE id = %s", self.a.usuario)[0][0], 0)
        self.assertEqual(self.destino("SELECT count(*) FROM jobs_relatorio WHERE diario_id = %s", self.a.diario)[0][0], 0)
        self.assertEqual(self.destino("SELECT count(*) FROM memorias_perfil WHERE usuario_id = %s", self.a.usuario)[0][0], 0)
        self.assertEqual(destino_colecao.get(where={"diario_id": self.a.diario})["ids"], [])
        # a outra conta segue inteira e nada se misturou
        self.assertEqual(self.destino("SELECT count(*) FROM memorias_perfil WHERE usuario_id = %s", self.b.usuario)[0][0], 1)
        self.assertEqual(len(destino_colecao.get(where={"diario_id": self.b.diario})["ids"]), 3)
        self.assertTrue(relatorio["verificacoes"]["exclusoes_reaplicadas"]["ok"])
        self.assertEqual(relatorio["exclusoes_reaplicadas"], 1)

    def test_o_registro_de_exclusoes_nao_entra_no_backup(self):
        pasta = self.fazer_backup()
        ContaRepoPostgres(self.momentos).excluir(self.a.usuario, self.a.diario)
        conteudo = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in pasta.rglob("*") if p.is_file())
        self.assertNotIn("exclusoes.jsonl", conteudo)
        linha = registro_exclusoes.ler()[0]
        self.assertEqual(set(linha), {"usuario_id", "diario_id", "identidade_hash", "em"})  # só ids e HMAC, nenhum conteúdo
        self.assertNotIn(self.a.externo, json.dumps(linha))

    def test_arquivo_adulterado_ou_backup_incompleto_e_recusado_sem_tocar_no_destino(self):
        pasta = self.fazer_backup()
        arquivo = next((pasta / "postgres").glob("memorias_perfil.csv"))
        arquivo.write_text(arquivo.read_text(encoding="utf-8") + "\nlinha,injetada\n", encoding="utf-8")
        with self.assertRaises(restauracao.BackupInvalido):
            self.restaurar(pasta)
        # o destino nem foi migrado: a conferência recusa antes de tocar em qualquer coisa
        self.assertEqual(self.destino("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'")[0][0], 0)
        completo = self.fazer_backup()
        (completo / "COMPLETO").unlink()
        with self.assertRaises(restauracao.BackupInvalido):
            self.restaurar(completo)

    def test_recusa_destino_que_ja_tem_dados(self):
        pasta = self.fazer_backup()
        self.restaurar(pasta)
        with self.assertRaises(restauracao.DestinoNaoVazio):
            restauracao.restaurar(pasta, self.destino_url, self.destino_chroma())

    def test_verificacao_reprovada_impede_reabrir(self):
        pasta = self.fazer_backup()
        colecao = self.destino_chroma()
        # um Momento órfão (diário que não existe) aparece no Chroma de destino antes da conferência
        colecao.add(ids=["orfao"], documents=["x"], embeddings=[[0.1] * DIMENSAO_EMBEDDING], metadatas=[{"diario_id": str(uuid4())}])
        with self.assertRaises(restauracao.DestinoNaoVazio):
            self.restaurar(pasta, colecao)
        # forçando a inconsistência depois de restaurar: a conferência reprova e o tráfego continua fechado
        colecao2 = self.destino_chroma()  # o destino já foi criado e migrado pela tentativa anterior
        with patch.object(restauracao, "_carregar_chroma", side_effect=lambda *a, **k: colecao2.add(
                ids=["orfao"], documents=["x"], embeddings=[[0.1] * DIMENSAO_EMBEDDING], metadatas=[{"diario_id": str(uuid4())}])):
            relatorio = restauracao.restaurar(pasta, self.destino_url, colecao2)
        self.assertFalse(relatorio["ok"])
        self.assertFalse(relatorio["verificacoes"]["sem_orfaos_chroma"]["ok"])
        with self.assertRaises(restauracao.ReaberturaRecusada):
            restauracao.reabrir(self.destino_url)
        self.assertEqual(self.destino("SELECT valor FROM controle_operacao WHERE chave = 'manutencao'")[0][0], "ligada")


class TestManutencaoNaApi(unittest.TestCase):
    def test_mutacoes_recebem_503_manutencao_e_leituras_seguem(self):
        from fastapi.testclient import TestClient

        from equilibrium.api.app import criar_app
        from equilibrium.dominio import fakes

        ligada = {"v": True}
        app = criar_app(repo=fakes.FakeChatRepo(), resolver=lambda _t: t.Contexto("u", "d", "r"), manutencao=lambda: ligada["v"])
        http = TestClient(app, raise_server_exceptions=False)
        h = {"Authorization": "Bearer x"}
        r = http.post("/v1/chat/ativo", headers=h, json={"confirmar_substituicao": False})
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["codigo"], "manutencao")
        self.assertIn("request_id", r.json())
        self.assertEqual(r.headers["Retry-After"], "30")
        self.assertEqual(http.get("/health").status_code, 200)  # leituras e sondas seguem
        self.assertEqual(http.get("/v1/me", headers=h).status_code, 200)
        ligada["v"] = False
        self.assertNotEqual(http.post("/v1/chat/ativo", headers=h, json={"confirmar_substituicao": False}).status_code, 503)

    def test_sem_verificador_a_api_nao_consulta_banco_nenhum(self):
        from fastapi.testclient import TestClient

        from equilibrium.api.app import criar_app

        self.assertEqual(TestClient(criar_app()).get("/health").status_code, 200)


if __name__ == "__main__":
    unittest.main()
