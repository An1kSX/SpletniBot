FROM python:3.14-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd --create-home app
COPY --chown=app:app app ./app

USER app

CMD ["python", "-m", "app.main"]

FROM base AS checks

ENV RUFF_CACHE_DIR=/app/local/ruff

USER root
COPY --chown=app:app requirements-dev.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements-dev.txt \
    && mkdir local \
    && chown app:app local
COPY --chown=app:app tests ./tests

USER app
CMD ["sh", "-c", "ruff check . && ruff format --check . && pytest -q"]

FROM base AS runtime
