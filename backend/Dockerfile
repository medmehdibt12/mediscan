# Contexte de build = racine du dépôt (voir docker-compose.yml)
# Étape 1 : construit l'application web (React) ; Node n'est pas conservé dans l'image finale.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.12-slim
ARG INSTALL_ML=0
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt backend/requirements-ml.txt /tmp/
# INSTALL_ML=1 : ajoute torch / transformers / easyocr (image beaucoup plus lourde, nécessaire pour scanner)
RUN if [ "$INSTALL_ML" = "1" ]; then pip install -r /tmp/requirements-ml.txt; else pip install -r /tmp/requirements.txt; fi
COPY backend /srv/backend
COPY data /srv/data
COPY --from=web /web/dist /srv/frontend/dist
RUN useradd -m app && chown -R app /srv
USER app
WORKDIR /srv/backend
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request as u; u.urlopen('http://localhost:8000/health')" || exit 1
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
