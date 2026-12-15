"""Testes offline para o resolvedor de identidade Supabase."""

from __future__ import annotations

import time
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from equilibrium.bordas.erros import NaoAutorizado
from equilibrium.bordas.identidade_supabase import criar_resolvedor_supabase

EMISSOR_VALIDO = "https://projeto.supabase.co/auth/v1"
SUB_VALIDO = str(uuid.uuid4())


def _gerar_par_rsa():
    privada = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return privada, privada.public_key()


def _assinar_jwt(privada, **overrides) -> str:
    agora = int(time.time())
    payload = {
        "sub": SUB_VALIDO,
        "iss": EMISSOR_VALIDO,
        "aud": "authenticated",
        "role": "authenticated",
        "exp": agora + 300,
    }
    payload.update(overrides)
    return jwt.encode(payload, privada, algorithm="RS256", headers={"kid": "k1"})


class TestIdentidadeSupabase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.privada, cls.publica = _gerar_par_rsa()
        cls.outra_privada, _ = _gerar_par_rsa()

    def _criar_resolvedor(self, *, erro_jwks=None):
        jwk_client = SimpleNamespace()
        if erro_jwks is not None:
            def _falhar(_token):
                raise erro_jwks
            jwk_client.get_signing_key_from_jwt = _falhar
        else:
            jwk_client.get_signing_key_from_jwt = lambda _token: SimpleNamespace(key=self.publica)

        with patch("equilibrium.bordas.identidade_supabase.jwt.PyJWKClient", return_value=jwk_client):
            return criar_resolvedor_supabase(EMISSOR_VALIDO)

    def test_token_valido_provisiona_com_issuer_e_sub(self) -> None:
        resolvedor = self._criar_resolvedor()
        token = _assinar_jwt(self.privada)
        with patch(
            "equilibrium.bordas.identidade_supabase.provisionar_conta",
            return_value=("usr-1", "dia-1"),
        ) as mock_prov:
            ctx = resolvedor(token)

        mock_prov.assert_called_once_with(EMISSOR_VALIDO, SUB_VALIDO)
        self.assertEqual(ctx.usuario_id, "usr-1")
        self.assertEqual(ctx.diario_id, "dia-1")
        self.assertTrue(ctx.request_id)

    def test_token_expirado_rejeita_sem_provisionar(self) -> None:
        resolvedor = self._criar_resolvedor()
        token = _assinar_jwt(self.privada, exp=int(time.time()) - 10)
        with patch("equilibrium.bordas.identidade_supabase.provisionar_conta") as mock_prov:
            with self.assertRaises(NaoAutorizado):
                resolvedor(token)
        mock_prov.assert_not_called()

    def test_issuer_invalido_rejeita_sem_provisionar(self) -> None:
        resolvedor = self._criar_resolvedor()
        token = _assinar_jwt(self.privada, iss="https://outro.supabase.co/auth/v1")
        with patch("equilibrium.bordas.identidade_supabase.provisionar_conta") as mock_prov:
            with self.assertRaises(NaoAutorizado):
                resolvedor(token)
        mock_prov.assert_not_called()

    def test_audience_invalida_rejeita_sem_provisionar(self) -> None:
        resolvedor = self._criar_resolvedor()
        token = _assinar_jwt(self.privada, aud="anon")
        with patch("equilibrium.bordas.identidade_supabase.provisionar_conta") as mock_prov:
            with self.assertRaises(NaoAutorizado):
                resolvedor(token)
        mock_prov.assert_not_called()

    def test_role_invalida_rejeita_sem_provisionar(self) -> None:
        resolvedor = self._criar_resolvedor()
        token = _assinar_jwt(self.privada, role="anon")
        with patch("equilibrium.bordas.identidade_supabase.provisionar_conta") as mock_prov:
            with self.assertRaises(NaoAutorizado):
                resolvedor(token)
        mock_prov.assert_not_called()

    def test_is_anonymous_true_com_role_authenticated_rejeita_sem_provisionar(self) -> None:
        resolvedor = self._criar_resolvedor()
        token = _assinar_jwt(self.privada, role="authenticated", is_anonymous=True)
        with patch("equilibrium.bordas.identidade_supabase.provisionar_conta") as mock_prov:
            with self.assertRaises(NaoAutorizado):
                resolvedor(token)
        mock_prov.assert_not_called()

    def test_assinatura_errada_rejeita_sem_provisionar(self) -> None:
        resolvedor = self._criar_resolvedor()
        token = _assinar_jwt(self.outra_privada)
        with patch("equilibrium.bordas.identidade_supabase.provisionar_conta") as mock_prov:
            with self.assertRaises(NaoAutorizado):
                resolvedor(token)
        mock_prov.assert_not_called()

    def test_erro_jwks_rejeita_sem_provisionar(self) -> None:
        resolvedor = self._criar_resolvedor(erro_jwks=jwt.PyJWKClientError("falha jwks"))
        token = _assinar_jwt(self.privada)
        with patch("equilibrium.bordas.identidade_supabase.provisionar_conta") as mock_prov:
            with self.assertRaises(NaoAutorizado):
                resolvedor(token)
        mock_prov.assert_not_called()


if __name__ == "__main__":
    unittest.main()
