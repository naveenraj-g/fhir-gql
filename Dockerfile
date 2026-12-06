# fhir-gql — the GraphQL gateway in front of fhir-server.
#
# Two stages so the final image carries no compilers or build tools: the
# builder installs the locked dependencies into a virtualenv, the runtime image
# copies only that virtualenv and the application code.

# ── Stage 1: dependency builder ───────────────────────────────────────────────
FROM python:3.14-slim AS builder

# uv is copied from its official image: no curl, no install script.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

# Dependencies first, so this layer is cached until pyproject.toml / uv.lock
# change (the application code changes far more often).
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache

# ── Stage 2: runtime image ────────────────────────────────────────────────────
FROM python:3.14-slim AS runtime

# Non-root user: a container should never run the app as root.
RUN groupadd --gid 1001 appgroup \
    && useradd --uid 1001 --gid appgroup --no-create-home --shell /sbin/nologin appuser

WORKDIR /app

COPY --from=builder --chown=appuser:appgroup /app/.venv /app/.venv

# Application code and its checked-in configuration. configs/ is read from the
# working directory (app/core/config.py), so it must sit next to app/. Secrets
# are NOT here (.dockerignore): real values come in as environment variables.
COPY --chown=appuser:appgroup app ./app
COPY --chown=appuser:appgroup configs ./configs

USER appuser

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

EXPOSE 8000

# /health needs no authentication and no downstream (fhir-server, Redis) so it
# only answers "is this process serving requests".
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

# One worker: the rate limiter falls back to a per-process store when Redis is
# down, and Redis (shared) is what coordinates several instances anyway.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
