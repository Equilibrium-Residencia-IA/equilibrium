"""Contrato T0 do domínio: tipos, portas e fakes compartilhados entre Pessoa A e Pessoa B.

Mudanças neste pacote exigem aviso ao outro lado (ver `CONTRATO.md` nesta pasta).
"""
"""Domínio do backend multiusuário: tipos, ports e fakes (§2 "Fronteiras do código novo")."""

from equilibrium.dominio import fakes, portas, tipos

__all__ = ["fakes", "portas", "tipos"]
