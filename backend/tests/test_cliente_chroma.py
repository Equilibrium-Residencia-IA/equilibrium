"""E4/B4.2: o ChromaDB é um serviço HTTP em produção; pasta local só em desenvolvimento."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from equilibrium.bordas.chroma import cliente as C

LIMPO = {k: "" for k in ("CHROMA_HOST", "CHROMA_PORT", "CHROMA_SSL", "CHROMA_TOKEN")}


class TestClienteChroma(unittest.TestCase):
    def test_com_host_usa_http_com_porta_ssl_e_token(self):
        env = {**LIMPO, "CHROMA_HOST": "chroma", "CHROMA_PORT": "8100", "CHROMA_SSL": "1", "CHROMA_TOKEN": "tk"}
        with patch.dict(os.environ, env), patch.object(C.chromadb, "HttpClient") as http, \
                patch.object(C.chromadb, "PersistentClient") as local:
            C.criar_cliente(Path("x"))
        http.assert_called_once_with(host="chroma", port=8100, ssl=True, headers={"Authorization": "Bearer tk"})
        local.assert_not_called()

    def test_http_sem_token_nem_ssl(self):
        with patch.dict(os.environ, {**LIMPO, "CHROMA_HOST": "chroma"}), patch.object(C.chromadb, "HttpClient") as http:
            C.criar_cliente(Path("x"))
        http.assert_called_once_with(host="chroma", port=8000, ssl=False, headers=None)

    def test_porta_invalida_falha(self):
        with patch.dict(os.environ, {**LIMPO, "CHROMA_HOST": "chroma", "CHROMA_PORT": "abc"}):
            with self.assertRaises(C.ChromaMalConfigurado):
                C.criar_cliente(Path("x"))

    def test_sem_host_em_desenvolvimento_usa_a_pasta_local(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta, \
                patch.dict(os.environ, {**LIMPO, "ENVIRONMENT": "local"}):
            cliente = C.criar_cliente(Path(pasta) / "c")
            self.assertTrue((Path(pasta) / "c").exists())
            del cliente

    def test_sem_host_em_producao_falha_fechada(self):
        with patch.dict(os.environ, {**LIMPO, "ENVIRONMENT": "producao"}), \
                patch.object(C.chromadb, "PersistentClient") as local:
            with self.assertRaisesRegex(C.ChromaMalConfigurado, "CHROMA_HOST"):
                C.criar_cliente(Path("x"))
        local.assert_not_called()

    def test_os_tres_pontos_de_uso_passam_pelo_criador(self):
        raiz = Path(__file__).resolve().parents[1] / "src" / "equilibrium"
        for arquivo in ("bordas/chroma/momentos.py", "integracoes/armazenamento.py", "integracoes/referencias.py"):
            self.assertNotIn("PersistentClient(", (raiz / arquivo).read_text(encoding="utf-8"), arquivo)


if __name__ == "__main__":
    unittest.main()
