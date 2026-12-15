"""Testes unitários e de integração Postgres da autenticação local (E7)."""

from __future__ import annotations

import os
import unittest
import uuid

from fastapi.testclient import TestClient

from equilibrium.api.app import criar_app
from equilibrium.autenticacao import local as auth_local
from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import ErroDominio


def _postgres_disponivel() -> bool:
    try:
        with conectar() as conn:
            conn.execute("SELECT 1")
            conn.execute("SELECT 1 FROM credenciais_locais LIMIT 0")
            conn.execute("SELECT 1 FROM sessoes_refresh LIMIT 0")
        return True
    except Exception:
        return False


class TestAuthLocalUnitario(unittest.TestCase):
    def test_scrypt_hash_e_verificacao(self) -> None:
        h1 = auth_local.gerar_hash_senha("segredo123")
        h2 = auth_local.gerar_hash_senha("segredo123")
        self.assertNotEqual(h1, h2)
        self.assertTrue(h1.startswith("scrypt$"))
        self.assertTrue(auth_local.verificar_senha("segredo123", h1))
        self.assertFalse(auth_local.verificar_senha("outrasenha", h1))
        self.assertFalse(auth_local.verificar_senha("segredo123", "invalido"))

    def test_normalizar_email_e_validar_senha(self) -> None:
        self.assertEqual(
            auth_local.normalizar_email("  Usuario@Exemplo.COM "),
            "usuario@exemplo.com",
        )
        for invalido in ["sem-arroba", "@dominio.com", "user@", "user@localhost", "user@.com"]:
            with self.assertRaises(ErroDominio):
                auth_local.normalizar_email(invalido)

        self.assertEqual(auth_local.validar_senha("12345678"), "12345678")
        with self.assertRaises(ErroDominio):
            auth_local.validar_senha("1234567")


@unittest.skipUnless(_postgres_disponivel(), "PostgreSQL ou migração 0010 indisponível")
class TestAuthLocalIntegracao(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(criar_app())
        self.emails: list[str] = []

    def tearDown(self) -> None:
        if not self.emails:
            return
        with conectar() as conn:
            conn.execute(
                "DELETE FROM usuarios WHERE emissor_identidade = 'local' AND id_externo = ANY(%s)",
                (self.emails,),
            )

    def _novo_email(self) -> str:
        email = f"auth-{uuid.uuid4().hex[:12]}@teste.local"
        self.emails.append(email)
        return email

    def test_cadastro_me_duplicado_e_login_invalido(self) -> None:
        email = self._novo_email()
        r = self.client.post("/v1/auth/cadastro", json={"email": f" {email.upper()} ", "senha": "senha-forte-1"})
        self.assertEqual(r.status_code, 201)
        dados = r.json()
        self.assertIn("access_token", dados)
        self.assertIn("refresh_token", dados)
        self.assertIn("usuario_id", dados)
        self.assertIn("diario_id", dados)

        me = self.client.get("/v1/me", headers={"Authorization": f"Bearer {dados['access_token']}"})
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["usuario_id"], dados["usuario_id"])
        self.assertEqual(me.json()["diario_id"], dados["diario_id"])

        dup = self.client.post("/v1/auth/cadastro", json={"email": email, "senha": "senha-forte-1"})
        self.assertEqual(dup.status_code, 409)

        err = self.client.post("/v1/auth/login", json={"email": email, "senha": "senha-errada"})
        self.assertEqual(err.status_code, 401)

    def test_rotacao_refresh_e_logout(self) -> None:
        email = self._novo_email()
        cad = self.client.post("/v1/auth/cadastro", json={"email": email, "senha": "senha-forte-1"}).json()
        rt1 = cad["refresh_token"]

        ren = self.client.post("/v1/auth/renovar", json={"refresh_token": rt1})
        self.assertEqual(ren.status_code, 200)
        rt2 = ren.json()["refresh_token"]
        self.assertNotEqual(rt1, rt2)

        reuso = self.client.post("/v1/auth/renovar", json={"refresh_token": rt1})
        self.assertEqual(reuso.status_code, 401)

        sair1 = self.client.post("/v1/auth/sair", json={"refresh_token": rt2})
        self.assertEqual(sair1.status_code, 204)
        sair2 = self.client.post("/v1/auth/sair", json={"refresh_token": rt2})
        self.assertEqual(sair2.status_code, 204)

        apos_logout = self.client.post("/v1/auth/renovar", json={"refresh_token": rt2})
        self.assertEqual(apos_logout.status_code, 401)

    def test_conta_inativa_bloqueada_e_isolamento(self) -> None:
        email1 = self._novo_email()
        email2 = self._novo_email()
        c1 = self.client.post("/v1/auth/cadastro", json={"email": email1, "senha": "senha-forte-1"}).json()
        c2 = self.client.post("/v1/auth/cadastro", json={"email": email2, "senha": "senha-forte-2"}).json()
        self.assertNotEqual(c1["usuario_id"], c2["usuario_id"])
        self.assertNotEqual(c1["diario_id"], c2["diario_id"])

        with conectar() as conn:
            conn.execute(
                "UPDATE usuarios SET estado = 'inativo' WHERE id = %s::uuid",
                (c1["usuario_id"],),
            )

        self.assertEqual(
            self.client.post("/v1/auth/login", json={"email": email1, "senha": "senha-forte-1"}).status_code,
            401,
        )
        self.assertEqual(
            self.client.post("/v1/auth/renovar", json={"refresh_token": c1["refresh_token"]}).status_code,
            401,
        )
        self.assertEqual(
            self.client.post("/v1/auth/login", json={"email": email2, "senha": "senha-forte-2"}).status_code,
            200,
        )
