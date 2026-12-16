# Backup e restauração coordenados (B6.7, §7, REQ-11)

## O que existe

| Peça | Onde | Para quê |
|---|---|---|
| `backend/scripts/backup.py` | serviço `backup` do compose (`--profile operacao`) | pausa mutações, reconcilia ações incertas, tira o snapshot e grava manifesto + `COMPLETO` |
| `backend/scripts/restaurar.py` | mesmo serviço, com o comando trocado | restaura **em banco isolado**, reaplica exclusões, verifica e deixa o tráfego fechado |
| `controle_operacao` (migração 0015) | PostgreSQL | pausa de mutações compartilhada entre instâncias; a API devolve `503 manutencao` em POST/PUT/PATCH/DELETE |
| `EQ_REGISTRO_EXCLUSOES` (`/registro/exclusoes.jsonl`) | volume `registro` | registro mínimo de contas excluídas, **fora dos backups** |

## Fazer um backup

```powershell
docker compose -f deploy/docker-compose.dokploy.yml --profile operacao run --rm backup
```

Cria `/backups/<UTC>/` no volume `backups`:

- `postgres/<tabela>.csv`: uma transação `REPEATABLE READ` somente leitura (um instante único), tabelas na ordem das chaves estrangeiras.
- `chroma/momentos.jsonl`: Momentos com resumo, metadados e embeddings (a restauração não reembeda).
- `manifesto.json`: revisões dos diários, contagens por conta, publicações pendentes na outbox, estados dos jobs, ações incertas, migrações aplicadas e SHA-256 de cada arquivo.
- `COMPLETO`: gravado por último. **Sem ele o backup não vale** (falha no meio apaga a pasta e libera a pausa).

Não entram: `schema_migrations` (vem das migrações), `indices_referencia` (derivado; reconstrua) e `controle_operacao`.

> **Os arquivos têm dados pessoais em texto claro.** Copie-os para fora do servidor **cifrados** e com acesso restrito. O script não cifra nem envia: isso é decisão de operação (ver "Decisões abertas").

O **registro de exclusões** (`volume registro`) NÃO está no backup, de propósito. Copie-o por um caminho separado, também protegido. O serviço `backup` o monta somente leitura.

## Restaurar (sempre em rede e banco isolados, nunca por cima da produção)

1. Crie um banco vazio e um Chroma vazio de destino.
2. `python backend/scripts/restaurar.py --origem /backups/<UTC> --destino-url postgresql://.../eq_restore [--chroma-pasta DIR]`
3. O script: **(a)** confere `COMPLETO`, manifesto e SHA-256, e recusa antes de tocar no destino; **(b)** aplica as migrações e exige destino sem contas; **(c)** liga a pausa de mutações; **(d)** carrega PostgreSQL e Chroma; **(e)** reaplica as exclusões de conta do registro externo (as posteriores ao backup); **(f)** verifica.
4. Verificações: vínculo conta↔diário em ambos os sentidos, nenhum Momento órfão no Chroma, contagens por conta (memórias, conversas, jobs, ações) iguais ao manifesto, revisões dos diários, Momentos por diário, migrações iguais e nenhuma conta excluída presente.
5. Saída `0` = verificação OK; `1` = reprovada (**não reabra**); `2` = backup inválido, adulterado ou destino com dados.
6. Só com a verificação OK: `python backend/scripts/restaurar.py --reabrir --destino-url ...`. Com verificação reprovada, o `--reabrir` é recusado.
7. Depois: reconstrua o índice de referências (`python -m equilibrium.integracoes.referencias construir`); a outbox é reconciliada pelo worker (reentrega por lease vencido).

Em produção real a restauração substitui o servidor; o roteiro é o mesmo, apontando o destino para o banco novo antes de trocar o roteamento.

## Evidência

- Testes: `backend/tests/test_backup_restauracao.py` (13): manifesto, pausa durante o backup, backup interrompido, restauração com conferência, conta excluída depois do backup que continua excluída, registro fora do backup, arquivo adulterado e backup incompleto recusados, destino não vazio, reabertura recusada com verificação reprovada, `503 manutencao` na API.
- Ensaio de ponta a ponta no Compose isolado (Postgres, Chroma por HTTP, API e serviço de backup reais): duas contas sintéticas, backup, exclusão da conta A pela API, restauração do backup anterior em banco novo: 1 exclusão reaplicada, só a conta B voltou, todas as 7 verificações OK, tráfego fechado até `--reabrir`.

## Limites conhecidos

- **Exclusão de conversa (Adendo A):** a restauração reaplica as exclusões de **conta** pelo registro externo. A tabela `exclusoes_conversa` vem do próprio backup, então uma conversa concluída **depois** do backup reaparece até ser concluída de novo. Fechar isso exige um registro externo de conversas (decisão abaixo).
- Backup lógico em Python: não há ponto de recuperação contínuo (PITR); a perda possível é tudo o que mudou desde o último backup.
- O backup pausa as mutações por alguns segundos a minutos (tamanho dos dados). Leituras seguem.
- Teste periódico de restauração (§7) ainda não está agendado.

## Decisões abertas (suas)

1. **Destino fora do servidor e cifragem** (S3/Backblaze/disco externo; chave de cifra e quem a guarda).
2. **Frequência e retenção** dos backups, e quem executa o teste periódico de restauração.
3. **Registro externo para exclusões de conversa**: incluir no mesmo arquivo (fecha o limite acima, ao custo de gravar fora do banco em toda conclusão de check-in).
4. **Backup lógico ou `pg_dump`/WAL**: o lógico foi escolhido por rodar na própria imagem e ser verificável sem ferramentas extras; para ponto de recuperação contínuo, adotar WAL arquivado.
