# Versão única do Python, igual à declarada em pyproject.toml (feedback da Sprint 1).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/src

WORKDIR /app

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY pyproject.toml ./
COPY src/ ./src/
COPY db/ ./db/
COPY tests/ ./tests/
COPY services/ ./services/
# Snapshots do scraping (fallback offline), páginas do portal, contexto coletado
# (usado pelo benchmark) e layout da planta (RPA de associação).
COPY data/fixtures/ ./data/fixtures/
COPY data/external/ ./data/external/
COPY data/associations/ ./data/associations/
COPY portal/site/ ./portal/site/

RUN mkdir -p /app/data/drop /app/data/archive /app/data/manual \
             /app/data/nameplates_drop /app/data/nameplates_archive \
             /app/data/outbox /app/logs /app/reports /app/evidencias

# Orquestrador por padrão (o dashboard sobrescreve o command no compose).
CMD ["python", "-m", "digitaltwin.main", "run"]
