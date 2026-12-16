"""Reprodução de incidente sem conteúdo (Adendo B, camada 5): `python -m equilibrium.rastreabilidade.repro --request-id X`.

Lê só metadados: para cada turno ou job com aquele `request_id`, devolve ids, estado, código, tentativa, momentos e o
**manifesto de execução** (commit, lock, prompt, esquemas, políticas, modelo, embedding, flags permitidas). Nunca
lê mensagem, recibo, Momento ou Perfil. Com o manifesto em mãos, reexecute os cenários sintéticos versionados:
`python -m equilibrium.evals.run --suite turno --providers fake`. Sai com 2 se o request_id não existe.
"""

from __future__ import annotations

import argparse
import json
import sys

from equilibrium.bordas.db import conectar


def reunir(request_id: str) -> dict:
    with conectar() as c:
        turnos = c.execute(
            "SELECT t.id, t.estado, t.codigo, t.criado_em, t.manifest_hash, m.conteudo FROM turnos t"
            " LEFT JOIN manifestos_execucao m ON m.manifest_hash = t.manifest_hash"
            " WHERE t.request_id = %s ORDER BY t.criado_em", (request_id,)).fetchall()
        jobs = c.execute(
            "SELECT j.id, j.estado, j.codigo_erro, j.tentativas, j.republicacoes, j.criado_em, j.manifest_hash, m.conteudo"
            " FROM jobs_relatorio j LEFT JOIN manifestos_execucao m ON m.manifest_hash = j.manifest_hash"
            " WHERE j.correlacao::jsonb ->> 'request_id' = %s ORDER BY j.criado_em", (request_id,)).fetchall()
    return {
        "request_id": request_id,
        "turnos": [{"turno_id": str(i), "estado": e, "codigo": cod, "criado_em": cr.isoformat(),
                    "manifest_hash": mh, "manifesto": man} for i, e, cod, cr, mh, man in turnos],
        "jobs": [{"job_id": str(i), "estado": e, "codigo_erro": cod, "tentativas": tent, "republicacoes": rep,
                  "criado_em": cr.isoformat(), "manifest_hash": mh, "manifesto": man}
                 for i, e, cod, tent, rep, cr, mh, man in jobs],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--request-id", required=True)
    args = parser.parse_args(argv)
    achado = reunir(args.request_id)
    print(json.dumps(achado, ensure_ascii=False, indent=2, default=str))
    return 0 if achado["turnos"] or achado["jobs"] else 2


if __name__ == "__main__":
    sys.exit(main())
