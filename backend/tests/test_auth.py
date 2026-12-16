"""Login próprio: cadastro, entrada, renovação, saída e recuperação de senha (PostgreSQL real, via testar.py)."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient

from equilibrium.api.app import criar_app
from equilibrium.bordas import identidade, senhas
from equilibrium.bordas.db import conectar
from equilibrium.bordas.postgres.credenciais import MAX_FALHAS, CredenciaisRepoPostgres

SENHA = "uma-senha-boa-123"


class TestSenhas(unittest.TestCase):
    def test_hash_verifica_e_nao_contem_a_senha(self):
        h = senhas.gerar_hash(SENHA)
        self.assertNotIn(SENHA, h)
        self.assertTrue(senhas.verificar(SENHA, h))
        self.assertFalse(senhas.verificar(SENHA + "x", h))
        self.assertNotEqual(h, senhas.gerar_hash(SENHA))  # sal diferente

    def test_sem_conta_nunca_confere(self):
        self.assertFalse(senhas.verificar(SENHA, None))
        self.assertFalse(senhas.verificar(SENHA, "lixo"))

    def test_politica(self):
        self.assertIsNone(senhas.problema_na_senha(SENHA, "a@b.co"))
        for ruim in ("curta", "x" * 129, "aaaaaaaaaa", "        "):
            self.assertIsNotNone(senhas.problema_na_senha(ruim), ruim)
        self.assertIsNotNone(senhas.problema_na_senha("pessoa@x.com", "pessoa@x.com"))

    def test_email(self):
        self.assertTrue(senhas.email_valido("a@b.co"))
        for ruim in ("a", "a@b", "a b@c.d", "@b.co", "a@" + "b" * 260 + ".co"):
            self.assertFalse(senhas.email_valido(ruim), ruim)
        self.assertEqual(senhas.normalizar_email("  Voce@Local.DEV "), "voce@local.dev")


class TestApiAuth(unittest.TestCase):
    def setUp(self):
        p = patch.dict(os.environ, {"ENVIRONMENT": "local"})  # `token_dev` só existe em local
        p.start()
        self.addCleanup(p.stop)
        self.repo = CredenciaisRepoPostgres()
        self.http = TestClient(criar_app(credenciais_repo=self.repo), raise_server_exceptions=False)
        self.email = f"teste-{uuid4().hex[:10]}@exemplo.com"
        self.addCleanup(self._apagar)

    def _apagar(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id IN (SELECT usuario_id FROM credenciais WHERE email = %s)", (self.email,))

    def cadastrar(self, email=None, senha=SENHA):
        return self.http.post("/v1/auth/cadastro", json={"email": email or self.email, "senha": senha})

    def entrar(self, senha=SENHA, email=None):
        return self.http.post("/v1/auth/entrar", json={"email": email or self.email, "senha": senha})

    def test_cadastro_cria_conta_e_ja_entra(self):
        r = self.cadastrar()
        self.assertEqual(r.status_code, 201, r.text)
        corpo = r.json()
        ctx = identidade.resolver_identidade(corpo["token"])
        self.assertTrue(ctx.usuario_id and ctx.diario_id)
        self.assertEqual(corpo["expira_em_segundos"], 900)
        self.assertGreater(len(corpo["token_renovacao"]), 20)

    def test_cadastro_guarda_so_o_hash(self):
        self.cadastrar()
        with conectar() as c:
            h = c.execute("SELECT senha_hash FROM credenciais WHERE email = %s", (self.email,)).fetchone()[0]
            tem_token = c.execute("SELECT count(*) FROM sessoes_renovacao WHERE token_hash LIKE 'scrypt%%'").fetchone()[0]
        self.assertTrue(h.startswith("scrypt$"))
        self.assertNotIn(SENHA, h)
        self.assertEqual(tem_token, 0)

    def test_cadastro_repetido_e_409_sem_diferenciar_maiusculas(self):
        self.cadastrar()
        r = self.cadastrar(email=self.email.upper())
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["codigo"], "email_ja_cadastrado")

    def test_cadastro_valida_email_e_senha(self):
        r = self.cadastrar(email="sem-arroba")
        self.assertEqual((r.status_code, r.json()["codigo"]), (422, "email_invalido"))
        r = self.cadastrar(senha="curta")
        self.assertEqual((r.status_code, r.json()["codigo"]), (422, "senha_fraca"))
        self.assertEqual(self.entrar().status_code, 401)  # nada foi criado

    def test_entrar_com_senha_certa_e_errada(self):
        self.cadastrar()
        ok = self.entrar(email=self.email.upper())
        self.assertEqual(ok.status_code, 200, ok.text)
        ruim = self.entrar(senha="senha-errada-123")
        desconhecido = self.entrar(email="ninguem@exemplo.com")
        self.assertEqual((ruim.status_code, desconhecido.status_code), (401, 401))
        self.assertEqual(ruim.json()["mensagem"], desconhecido.json()["mensagem"])  # não revela se a conta existe

    def test_bloqueio_apos_erros_seguidos_e_sucesso_zera(self):
        self.cadastrar()
        for _ in range(MAX_FALHAS - 1):
            self.entrar(senha="errada-errada")
        self.assertEqual(self.entrar().status_code, 200)  # acertar zera o contador
        for _ in range(MAX_FALHAS):
            self.assertEqual(self.entrar(senha="errada-errada").status_code, 401)
        bloqueada = self.entrar()  # mesmo com a senha certa
        self.assertEqual(bloqueada.status_code, 429)
        with conectar() as c:  # passado o prazo, volta a funcionar
            c.execute("UPDATE credenciais SET bloqueado_ate = %s WHERE email = %s",
                      (datetime.now(timezone.utc) - timedelta(seconds=1), self.email))
        self.assertEqual(self.entrar().status_code, 200)

    def test_renovar_gira_o_token_e_o_antigo_morre(self):
        antigo = self.cadastrar().json()["token_renovacao"]
        r = self.http.post("/v1/auth/renovar", json={"token_renovacao": antigo})
        self.assertEqual(r.status_code, 200, r.text)
        novo = r.json()
        self.assertNotEqual(novo["token_renovacao"], antigo)
        identidade.resolver_identidade(novo["token"])
        self.assertEqual(self.http.post("/v1/auth/renovar", json={"token_renovacao": antigo}).status_code, 401)
        self.assertEqual(self.http.post("/v1/auth/renovar", json={"token_renovacao": novo["token_renovacao"]}).status_code, 200)

    def test_renovar_com_lixo_e_expirado(self):
        self.assertEqual(self.http.post("/v1/auth/renovar", json={"token_renovacao": "lixo"}).status_code, 401)
        tk = self.cadastrar().json()["token_renovacao"]
        with conectar() as c:
            c.execute("UPDATE sessoes_renovacao SET expira_em = now() - interval '1 second' WHERE usuario_id ="
                      " (SELECT usuario_id FROM credenciais WHERE email = %s)", (self.email,))
        self.assertEqual(self.http.post("/v1/auth/renovar", json={"token_renovacao": tk}).status_code, 401)

    def test_sair_revoga_a_renovacao(self):
        tk = self.cadastrar().json()["token_renovacao"]
        self.assertEqual(self.http.post("/v1/auth/sair", json={"token_renovacao": tk}).status_code, 204)
        self.assertEqual(self.http.post("/v1/auth/sair", json={"token_renovacao": "nunca-existiu"}).status_code, 204)
        self.assertEqual(self.http.post("/v1/auth/renovar", json={"token_renovacao": tk}).status_code, 401)

    def test_recuperacao_de_senha(self):
        antigo_refresh = self.cadastrar().json()["token_renovacao"]
        r = self.http.post("/v1/auth/esqueci-senha", json={"email": self.email})
        self.assertEqual(r.status_code, 202)
        token = r.json()["token_dev"]  # o ambiente de teste é local
        self.assertTrue(token)
        nova = "outra-senha-boa-456"
        self.assertEqual(self.http.post("/v1/auth/redefinir-senha", json={"token": token, "senha": nova}).status_code, 204)
        self.assertEqual(self.entrar(senha=SENHA).status_code, 401)
        self.assertEqual(self.entrar(senha=nova).status_code, 200)
        self.assertEqual(self.http.post("/v1/auth/renovar", json={"token_renovacao": antigo_refresh}).status_code, 401)
        # uso único
        r2 = self.http.post("/v1/auth/redefinir-senha", json={"token": token, "senha": "mais-uma-senha-789"})
        self.assertEqual((r2.status_code, r2.json()["codigo"]), (422, "token_invalido"))

    def test_recuperacao_nao_revela_se_a_conta_existe(self):
        r = self.http.post("/v1/auth/esqueci-senha", json={"email": "ninguem@exemplo.com"})
        self.assertEqual((r.status_code, r.json()["token_dev"]), (202, None))

    def test_redefinir_valida_senha_e_expiracao(self):
        self.cadastrar()
        token = self.http.post("/v1/auth/esqueci-senha", json={"email": self.email}).json()["token_dev"]
        r = self.http.post("/v1/auth/redefinir-senha", json={"token": token, "senha": "curta"})
        self.assertEqual((r.status_code, r.json()["codigo"]), (422, "senha_fraca"))
        with conectar() as c:
            c.execute("UPDATE redefinicoes_senha SET expira_em = now() - interval '1 second'")
        r = self.http.post("/v1/auth/redefinir-senha", json={"token": token, "senha": "uma-senha-nova-123"})
        self.assertEqual(r.json()["codigo"], "token_invalido")

    def test_novo_pedido_invalida_o_anterior(self):
        self.cadastrar()
        a = self.http.post("/v1/auth/esqueci-senha", json={"email": self.email}).json()["token_dev"]
        b = self.http.post("/v1/auth/esqueci-senha", json={"email": self.email}).json()["token_dev"]
        self.assertEqual(self.http.post("/v1/auth/redefinir-senha", json={"token": a, "senha": "uma-senha-nova-123"}).status_code, 422)
        self.assertEqual(self.http.post("/v1/auth/redefinir-senha", json={"token": b, "senha": "uma-senha-nova-123"}).status_code, 204)

    def test_conta_bloqueada_nao_entra_nem_renova(self):
        tk = self.cadastrar().json()["token_renovacao"]
        with conectar() as c:
            c.execute("UPDATE usuarios SET estado = 'bloqueado' WHERE id = (SELECT usuario_id FROM credenciais WHERE email = %s)",
                      (self.email,))
        self.assertEqual(self.entrar().status_code, 401)
        self.assertEqual(self.http.post("/v1/auth/renovar", json={"token_renovacao": tk}).status_code, 401)

    def test_excluir_a_conta_apaga_credencial_e_sessoes(self):
        self.cadastrar()
        with conectar() as c:
            uid = c.execute("SELECT usuario_id FROM credenciais WHERE email = %s", (self.email,)).fetchone()[0]
            c.execute("DELETE FROM usuarios WHERE id = %s", (uid,))
            n = c.execute("SELECT (SELECT count(*) FROM credenciais WHERE usuario_id = %s) +"
                          " (SELECT count(*) FROM sessoes_renovacao WHERE usuario_id = %s)", (uid, uid)).fetchone()[0]
        self.assertEqual(n, 0)

    def test_rotas_no_openapi_e_sem_segredos_nas_respostas_de_erro(self):
        paths = self.http.get("/openapi.json").json()["paths"]
        for p in ("cadastro", "entrar", "renovar", "sair", "esqueci-senha", "redefinir-senha"):
            self.assertIn(f"/v1/auth/{p}", paths)
        r = self.entrar(senha="errada-errada", email=self.email)
        self.assertNotIn("errada-errada", r.text)


if __name__ == "__main__":
    unittest.main()
