# Imagem do backend do Equilibrium (dev). API e worker compartilham a mesma imagem (§7).
FROM python:3.12-slim

WORKDIR /app

# Dependências primeiro (cache de camadas). torch/transformers deixam a imagem grande.
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Código (src, scripts, migrations) + acervo Markdown do RAG.
COPY backend/ ./backend/
COPY rag/ ./rag/
RUN pip install --no-cache-dir -e ./backend

ENV AMBIENTE=dev

EXPOSE 8000

# Aplica as migrações do PostgreSQL e sobe a API.
CMD ["sh", "-c", "python backend/scripts/migrar.py && uvicorn equilibrium.api.principal:app --host 0.0.0.0 --port 8000"]
