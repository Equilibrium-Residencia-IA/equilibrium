# Imagem do backend do Equilibrium (dev). API e worker compartilham a mesma imagem (§7).
FROM python:3.12-slim

WORKDIR /app

# Dependências primeiro (cache de camadas). torch em modo CPU-only deixa a imagem ~5x
# menor e o build bem mais rápido (o servidor não tem GPU; embeddings rodam em CPU).
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir -r requirements.txt

# Código (src, scripts, migrations) + acervo Markdown do RAG.
COPY backend/ ./backend/
COPY rag/ ./rag/
RUN pip install --no-cache-dir -e ./backend

EXPOSE 8000

RUN useradd -m app && mkdir -p /home/app/.cache/huggingface && chown -R app:app /app /home/app/.cache
USER app

# Aplica migrações, garante o índice de referências e sobe a API.
CMD ["sh", "-c", "python backend/scripts/migrar.py && python backend/scripts/bootstrap.py && uvicorn equilibrium.api.principal:app --host 0.0.0.0 --port 8000"]
