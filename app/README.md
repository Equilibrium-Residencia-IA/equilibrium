# App (celular)

Aplicativo em Expo Router. Ainda não implementado.

Estrutura prevista:

```text
app/
├── app/            # as 6 telas
├── src/rag-local/  # memória da pessoa, guardada no aparelho
└── src/ligar/      # botões CVV 188 / SAMU 192 (funcionam sem rede)
```

Regra da arquitetura: nenhuma chave de API fica no app. Tudo que usa chave ou modelo
passa pela API do backend.
