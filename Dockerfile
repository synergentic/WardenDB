FROM python:3.15-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

ARG WARDENDB_BRANCH=main
ARG WARDENDB_COMMIT=
ARG WARDENDB_TAG=

LABEL org.opencontainers.image.title="WardenDB" \
      org.opencontainers.image.revision="${WARDENDB_COMMIT}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    WARDENDB_HOST=0.0.0.0 \
    WARDENDB_PORT=8765 \
    WARDENDB_HEADLESS=1 \
    WARDENDB_CONFIG_DIR=/data \
    WARDENDB_BRANCH=${WARDENDB_BRANCH} \
    WARDENDB_COMMIT=${WARDENDB_COMMIT} \
    WARDENDB_TAG=${WARDENDB_TAG}

COPY pyproject.toml uv.lock README.md .python-version version.toml hatch_build.py ./
COPY src ./src

RUN uv sync --frozen --no-group gui --no-group dev

VOLUME ["/data"]
EXPOSE 8765

CMD ["uv", "run", "--no-sync", "wardendb", "--headless", "--host", "0.0.0.0", "--port", "8765"]
