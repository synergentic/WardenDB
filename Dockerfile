FROM python:3.15-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

ARG MYDBMCP_BRANCH=main
ARG MYDBMCP_COMMIT=
ARG MYDBMCP_TAG=

LABEL org.opencontainers.image.title="MyDBMCP" \
      org.opencontainers.image.revision="${MYDBMCP_COMMIT}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MYDBMCP_HOST=0.0.0.0 \
    MYDBMCP_PORT=8765 \
    MYDBMCP_HEADLESS=1 \
    MYDBMCP_CONFIG_DIR=/data \
    MYDBMCP_BRANCH=${MYDBMCP_BRANCH} \
    MYDBMCP_COMMIT=${MYDBMCP_COMMIT} \
    MYDBMCP_TAG=${MYDBMCP_TAG}

COPY pyproject.toml uv.lock README.md .python-version version.toml hatch_build.py ./
COPY src ./src

RUN uv sync --frozen --no-group gui --no-group dev

VOLUME ["/data"]
EXPOSE 8765

CMD ["uv", "run", "--no-sync", "mydbmcp", "--headless", "--host", "0.0.0.0", "--port", "8765"]
