# syntax=docker/dockerfile:1

FROM node:22.23.2-bookworm-slim AS web-builder

WORKDIR /build/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --ignore-scripts
COPY web/ ./
RUN npm run build


FROM python:3.11.14-slim-bookworm AS python-builder

ARG PIP_INDEX_URL=https://pypi.org/simple
ENV PIP_INDEX_URL=${PIP_INDEX_URL}

WORKDIR /build
RUN python -m venv /build/.venv
# Generated from uv.lock with:
# uv export --frozen --no-dev --no-default-groups --group onnx --no-emit-project \
#   --format requirements.txt --output-file requirements-runtime.txt
COPY requirements-runtime.txt ./
RUN /build/.venv/bin/python -m pip install --no-cache-dir --require-hashes \
    -r requirements-runtime.txt


FROM python:3.11.14-slim-bookworm AS runtime

ARG GIT_REVISION=unknown
LABEL org.opencontainers.image.revision=${GIT_REVISION}

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONPATH="/app/src" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN addgroup --system app \
    && adduser --system --ingroup app --home /app app

WORKDIR /app
COPY --from=python-builder --chown=app:app /build/.venv /app/.venv
COPY --from=web-builder --chown=app:app /build/web/dist /app/web/dist
COPY --chown=app:app src/ /app/src/
COPY --chown=app:app config/rag/query-rules.toml /app/config/rag/query-rules.toml
COPY --chown=app:app config/rag/lexical.toml /app/config/rag/lexical.toml
COPY --chown=app:app config/rag/ranking.toml /app/config/rag/ranking.toml
COPY --chown=app:app config/rag/fuzzy.toml /app/config/rag/fuzzy.toml
COPY --chown=app:app config/rag/public-demo.toml /app/config/rag/public-demo.toml
COPY --chown=app:app config/rag/local-full.toml /app/config/rag/local-full.toml
COPY --chown=app:app config/rag/hybrid-serving.toml /app/config/rag/hybrid-serving.toml
COPY --chown=app:app demo/public_data/ /app/demo/public_data/

USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/v1/health', timeout=3).read()"]

CMD ["python", "-m", "elden_rag.interfaces.cli", "serve", "--config", "/app/config/rag/public-demo.toml", "--project-root", "/app", "--output-root", "/app/artifacts/rag", "--host", "0.0.0.0", "--port", "8000"]
