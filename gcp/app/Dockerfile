# Imagen común para los 5 Cloud Run Services y los 2 Cloud Run Jobs.
# Contexto de build = raíz del repositorio (para reutilizar fixtures únicas).
#   docker build -f gcp/app/Dockerfile -t IMAGE .
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY gcp/app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY gcp/app/nexo_gcp ./nexo_gcp
COPY aws/src/nexo/fixtures/seed.json ./fixtures/seed.json
RUN useradd --uid 10001 --create-home app && chown -R app /app
USER 10001
ENV PORT=8080
# Services: gunicorn; Jobs: sobrescriben el comando con "python -m nexo_gcp <modo>"
CMD exec gunicorn --bind :${PORT} --workers 1 --threads 8 --timeout 60 nexo_gcp.services:app
