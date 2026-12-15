"""Teste de integração de sessão, diário e momentos com JWT Supabase + Postgres."""

from __future__ import annotations

import hashlib
import os
import time
import unittest
import uuid
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from equilibrium.api.app import criar_app
from equilibrium.bordas.db import conectar
from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres
from equilibrium.bordas.postgres.momentos import MomentoRepoPostgres
from equilibrium.dominio import tipos as t
from equilibrium.momentos.escrita_postgres import EscritaMomentosPostgres

EMISSOR_VALIDO = "https://projeto-teste.supabase.co/auth/v1"
DIMENSOES_EMBED = 384


def fake384(textos: list[str]) -> list[list[float]]:
    """Vetor determinístico de 384 floats derivado do hash do texto."""
    vetores: list[list[float]] = []
    for texto in textos:
        digest = hashlib.sha256(texto.encode("utf-8")).digest()
        base = [byte / 255.0 for byte in digest]
        vetores.append((base * (DIMENSOES_EMBED // len(base) + 1))[:DIMENSOES_EMBED])
    return vetores


def _gerar_par_rsa():
    privada = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return privada, privada.public_key()


def _assinar_jwt(privada, sub: str, **overrides) -> str:
    agora = int(time.time())
    payload = {
        "sub": sub,
        "iss": EMISSOR_VALIDO,
        "aud": "authenticated",
        "role": "authenticated",
        "exp": agora + 300,
    }
    payload.update(overrides)
    return jwt.encode(payload, privada, algorithm="RS256", headers={"kid": "k1"})


@unittest.skipUnless(
    os.getenv("TESTAR_PGVECTOR") == "1",
    "TESTAR_PGVECTOR=1 requerido para testes PostgreSQL",
)
class TestSessaoDiarioIntegracao(unittest.TestCase):
    """Valida provisionamento real no PG, isolamento por sub e escrita via API."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.privada, cls.publica = _gerar_par_rsa()

    def setUp(self) -> None:
        self.sub_a = str(uuid.uuid4())
        self.sub_b = str(uuid.uuid4())
        self.addCleanup(self._limpar_usuarios_teste, [self.sub_a, self.sub_b])

        jwk_client = SimpleNamespace(
            get_signing_key_from_jwt=lambda _token: SimpleNamespace(key=self.publica)
        )
        self.repo = MomentoRepoPostgres(embed=fake384)
        self.escrita = EscritaMomentosPostgres(embed=fake384)

        with (
            patch.dict(os.environ, {"SUPABASE_AUTH_URL": EMISSOR_VALIDO}),
            patch(
                "equilibrium.bordas.identidade_supabase.jwt.PyJWKClient",
                return_value=jwk_client,
            ),
        ):
            app = criar_app(
                momento_repo=self.repo,
                escrita_momentos=self.escrita,
                acao_repo=AcaoRepoPostgres(),
            )
        self.client = TestClient(app)

    def _limpar_usuarios_teste(self, subs: list[str]) -> None:
        with conectar() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM usuarios WHERE id_externo = ANY(%s)",
                    (subs,),
                )
            conn.commit()

    def _diario_do_sub(self, sub: str) -> str:
        with conectar() as conn:
            with conn.cursor() as cur:
                row = cur.execute(
                    """
                    SELECT d.id
                    FROM diarios d
                    JOIN usuarios u ON u.id = d.usuario_id
                    WHERE u.id_externo = %s
                    """,
                    (sub,),
                ).fetchone()
                self.assertIsNotNone(row)
                return str(row[0])

    def test_sessoes_mesmo_sub_isolamento_patch_delete_e_token_expirado(self) -> None:
        tok_a1 = _assinar_jwt(self.privada, self.sub_a, jti="sessao-1")
        tok_a2 = _assinar_jwt(self.privada, self.sub_a, jti="sessao-2")
        tok_b = _assinar_jwt(self.privada, self.sub_b)
        tok_expirado = _assinar_jwt(
            self.privada, self.sub_a, exp=int(time.time()) - 10
        )

        # Primeira sessão provisiona usuário + diário reais no PG.
        r1 = self.client.get(
            "/v1/momentos", headers={"Authorization": f"Bearer {tok_a1}"}
        )
        self.assertEqual(r1.status_code, 200, r1.text)
        diario_a = self._diario_do_sub(self.sub_a)

        momento = t.Momento(
            id=f"mom_{uuid.uuid4().hex[:12]}",
            diario_id=diario_a,
            revisao=1,
            resumo="Momento sintético",
            trecho_original="texto original",
            categoria="trabalho_estudos",
            envolve_conflito=False,
            data_do_acontecimento=date(2026, 1, 10),
            data_do_registro=date(2026, 1, 11),
            dia_ordinal=date(2026, 1, 10).toordinal(),
            estado_classificacao="classificada",
            emocoes=[
                {
                    "rotulo": "joy",
                    "grupo": "joy",
                    "score": 0.9,
                    "origem": "classificada",
                }
            ],
        )
        self.repo.criar(momento)

        # Segunda sessão com o mesmo sub recupera o mesmo diário e o momento.
        r2 = self.client.get(
            "/v1/momentos", headers={"Authorization": f"Bearer {tok_a2}"}
        )
        self.assertEqual(r2.status_code, 200, r2.text)
        self.assertEqual([m["id"] for m in r2.json()["itens"]], [momento.id])

        # Outro sub não vê o momento do titular.
        rb = self.client.get(
            "/v1/momentos", headers={"Authorization": f"Bearer {tok_b}"}
        )
        self.assertEqual(rb.status_code, 200, rb.text)
        self.assertEqual(rb.json()["itens"], [])

        # PATCH e DELETE como titular via API.
        rp = self.client.patch(
            f"/v1/momentos/{momento.id}",
            json={"revisao": 1, "resumo": "Momento editado"},
            headers={"Authorization": f"Bearer {tok_a2}"},
        )
        self.assertEqual(rp.status_code, 200, rp.text)
        self.assertEqual(rp.json()["resumo"], "Momento editado")
        self.assertEqual(rp.json()["revisao"], 2)

        rd = self.client.request(
            "DELETE",
            f"/v1/momentos/{momento.id}",
            json={"revisao": 2},
            headers={"Authorization": f"Bearer {tok_a1}"},
        )
        self.assertEqual(rd.status_code, 204, rd.text)

        r_pos = self.client.get(
            "/v1/momentos", headers={"Authorization": f"Bearer {tok_a1}"}
        )
        self.assertEqual(r_pos.status_code, 200, r_pos.text)
        self.assertEqual(r_pos.json()["itens"], [])

        # Token expirado é rejeitado.
        rexp = self.client.get(
            "/v1/momentos", headers={"Authorization": f"Bearer {tok_expirado}"}
        )
        self.assertEqual(rexp.status_code, 401, rexp.text)
