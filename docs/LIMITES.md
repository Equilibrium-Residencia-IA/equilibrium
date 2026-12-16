# Limites configuráveis

Fonte única: `backend/src/equilibrium/limites.py`. A API aplica e `GET /v1/limites` (sem sessão) publica os mesmos valores, então o cliente lê de lá
em vez de copiar números. Excesso devolve **422** com `codigo`, `mensagem` e `request_id`. Valor ausente, não numérico ou menor que o mínimo cai no
padrão: configuração errada nunca derruba a API nem abre um limite.

| Limite | Variável | Padrão | Erro (`codigo`) |
|---|---|---|---|
| Mensagem do turno (caracteres) | `MENSAGEM_MAX_CARACTERES` | 4000 | `mensagem_longa` (antes de reservar o turno: nada é gravado) |
| Página, padrão | `PAGINA_PADRAO` | 20 | - |
| Página, máximo | `PAGINA_MAXIMA` | 100 | `limite_invalido` (`limite` < 1 ou acima do máximo; vale para Momentos, memórias e relatórios) |
| Período de um relatório (dias, inclusivo) | `RELATORIO_MAX_DIAS` | 366 | `intervalo_excedido` |
| Filtro de datas das listagens (dias, inclusivo) | `CONSULTA_MAX_DIAS` | 366 | `intervalo_excedido`, `intervalo_invalido` (fim antes do início) |
| Janela para desfazer uma ação (horas) | `DESFAZER_JANELA_HORAS` | 24 | - |
| Validade da autorização de apoio próximo (min) | `APOIO_JANELA_MINUTOS` | 15 | - |
| Buscas de apoio por janela | `APOIO_LIMITE_BUSCAS` | 5 | 429 |
| Janela do limite de buscas (s) | `APOIO_LIMITE_JANELA_SEGUNDOS` | 600 | - |

Os valores seguem a decisão 9 de `docs/DECISOES.md`. Mudar um valor em produção é mudar a configuração e reiniciar a API (o apoio próximo lê na subida).
Decisão pendente: os limites ainda não têm versão; se o cliente passar a depender deles, vale registrar a versão no `/v1/limites`.
