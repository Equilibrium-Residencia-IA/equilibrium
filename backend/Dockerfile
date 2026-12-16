# Imagem única para a API, o worker (publicador + reconciliadores + consumidor) e a migração (B6.1).
# Contexto de build = raiz do repositório:  docker build -f backend/Dockerfile -t equilibrium-backend .
# Sem .env, sem chaves e sem dados na imagem: tudo entra por variáveis de ambiente em tempo de execução.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/backend/src \
    ENVIRONMENT=producao \
    HF_HOME=/modelos \
    EQ_DADOS_DIR=/data \
    EQ_REGISTRO_EXCLUSOES=/registro/exclusoes.jsonl \
    EQ_BACKUP_DIR=/backups

WORKDIR /app

# Dependências primeiro (camada em cache), só com hashes verificados. PyTorch é a versão de CPU.
COPY backend/requirements.linux.lock backend/requirements.linux.lock
RUN pip install --require-hashes -r backend/requirements.linux.lock \
    --extra-index-url https://download.pytorch.org/whl/cpu

COPY backend/src backend/src
COPY backend/scripts backend/scripts
COPY backend/migrations backend/migrations

# Usuário sem privilégios; /modelos recebe o cache dos modelos de embedding (volume nomeado no compose).
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin eq \
    && mkdir -p /modelos /data /registro /backups && chown -R eq /modelos /data /registro /backups
USER eq

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=5 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).status == 200 else 1)"

# API por padrão; o compose troca o comando para o worker (`python backend/scripts/worker.py`) e a migração.
CMD ["python", "-m", "uvicorn", "equilibrium.api.app:criar_app_producao", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--log-config", "/app/backend/src/equilibrium/api/uvicorn_logging.json"]
